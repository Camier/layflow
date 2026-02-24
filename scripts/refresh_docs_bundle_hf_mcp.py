#!/usr/bin/env python3
"""
Refresh the Hugging Face MCP auto-section in `SSOT_DOCS_BUNDLE_HF_MCP_MILVUS.md`.

This script connects to the Hugging Face MCP server over Streamable HTTP (JSON-RPC),
initializes a session, then calls these MCP tools:
  - hf_doc_search
  - paper_search
  - space_search

It updates ONLY the content between:
  <!-- AUTO-GENERATED:HF-MCP-START -->
  <!-- AUTO-GENERATED:HF-MCP-END -->

Security:
  - Reads token from env var HF_TOKEN (recommended) or --hf-token.
  - Never prints the token.
  - Does not write anywhere besides the docs bundle file (unless --dry-run).

Usage:
  HF_TOKEN=... python3 scripts/refresh_docs_bundle_hf_mcp.py
  python3 scripts/refresh_docs_bundle_hf_mcp.py --dry-run
  python3 scripts/refresh_docs_bundle_hf_mcp.py --endpoint https://huggingface.co/mcp
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple


AUTO_START = "<!-- AUTO-GENERATED:HF-MCP-START -->"
AUTO_END = "<!-- AUTO-GENERATED:HF-MCP-END -->"


@dataclass(frozen=True)
class McpServerInfo:
    name: str
    version: str
    website_url: str


class McpHttpClient:
    """Minimal MCP Streamable HTTP client for HF's server requirements."""

    def __init__(self, endpoint: str, hf_token: Optional[str]) -> None:
        self._endpoint = endpoint.rstrip("/")
        self._hf_token = hf_token
        self._session_id: Optional[str] = None
        self._next_id = 1
        self._server_info: Optional[McpServerInfo] = None

    @property
    def server_info(self) -> Optional[McpServerInfo]:
        return self._server_info

    def initialize(self) -> None:
        # HF MCP requires:
        # - accept header includes BOTH application/json and text/event-stream
        # - a session id (returned in response header mcp-session-id)
        req = {
            "jsonrpc": "2.0",
            "id": self._alloc_id(),
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "layflow-docs-bundle-refresh", "version": "0.1"},
            },
        }
        payload, headers = self._post_json(req, session_id=None)
        sid = headers.get("mcp-session-id") or headers.get("Mcp-Session-Id")
        if not sid:
            raise RuntimeError(
                "Hugging Face MCP server did not return a session id header (mcp-session-id)."
            )
        self._session_id = str(sid)

        try:
            server_info = (payload.get("result") or {}).get("serverInfo") or {}
            self._server_info = McpServerInfo(
                name=str(server_info.get("name") or ""),
                version=str(server_info.get("version") or ""),
                website_url=str(server_info.get("websiteUrl") or ""),
            )
        except Exception:
            # Non-fatal: still keep the session id and continue.
            self._server_info = None

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> str:
        if not self._session_id:
            raise RuntimeError("MCP session not initialized. Call initialize() first.")

        req = {
            "jsonrpc": "2.0",
            "id": self._alloc_id(),
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        }
        payload, _headers = self._post_json(req, session_id=self._session_id)
        result = payload.get("result") or {}
        content = result.get("content") or []
        # HF tools typically return a single {"type":"text","text":"..."} item.
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                return str(item.get("text") or "")
        # Fallback: stringify the whole thing.
        return json.dumps(payload, ensure_ascii=True, sort_keys=True)

    def _alloc_id(self) -> int:
        rid = self._next_id
        self._next_id += 1
        return rid

    def _post_json(self, body: Dict[str, Any], session_id: Optional[str]) -> Tuple[Dict[str, Any], Dict[str, str]]:
        data = json.dumps(body).encode("utf-8")
        headers = {
            "content-type": "application/json",
            # HF requirement (otherwise initialize returns 406):
            "accept": "application/json, text/event-stream",
        }
        if self._hf_token:
            headers["authorization"] = f"Bearer {self._hf_token}"
        if session_id:
            headers["mcp-session-id"] = session_id

        req = urllib.request.Request(self._endpoint, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                resp_headers = {k: v for (k, v) in resp.headers.items()}
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            # Attempt to read JSON error body.
            err_body = ""
            try:
                err_body = exc.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            raise RuntimeError(
                f"MCP request failed: HTTP {exc.code} {exc.reason}. Body: {err_body[:4000]}"
            ) from exc
        except Exception as exc:
            raise RuntimeError(f"MCP request failed: {exc}") from exc

        # Some MCP servers may respond via SSE; HF usually replies with JSON here, but we handle both.
        raw_stripped = raw.lstrip()
        if raw_stripped.startswith("data:") or "\n\ndata:" in raw:
            return self._parse_sse(raw), resp_headers

        try:
            payload = json.loads(raw)
        except Exception as exc:
            raise RuntimeError(f"Failed to parse MCP JSON response. First 200 chars: {raw[:200]!r}") from exc
        return payload, resp_headers

    def _parse_sse(self, raw: str) -> Dict[str, Any]:
        # Extremely small SSE parser: collect JSON objects from `data: ...` lines.
        objs: List[Dict[str, Any]] = []
        for line in raw.splitlines():
            line = line.strip()
            if not line.startswith("data:"):
                continue
            data = line[len("data:") :].strip()
            if not data:
                continue
            try:
                obj = json.loads(data)
            except Exception:
                continue
            if isinstance(obj, dict):
                objs.append(obj)
        if not objs:
            raise RuntimeError(f"SSE response had no JSON data lines. First 200 chars: {raw[:200]!r}")
        # Prefer the last message with a result.
        for obj in reversed(objs):
            if "result" in obj or "error" in obj:
                return obj
        return objs[-1]


def _extract_markdown_links(md: str) -> List[Tuple[str, str]]:
    """
    Extract markdown links of the form [text](url) from a markdown snippet.
    Returns list of (text, url) pairs, preserving order.
    """
    out: List[Tuple[str, str]] = []
    for m in re.finditer(r"\[([^\]]+)\]\((https?://[^)]+)\)", md):
        text = m.group(1).strip()
        url = m.group(2).strip()
        out.append((text, url))
    return out


def _dedupe_keep_order(items: Iterable[Tuple[str, str]]) -> List[Tuple[str, str]]:
    seen: set[str] = set()
    out: List[Tuple[str, str]] = []
    for text, url in items:
        key = url
        if key in seen:
            continue
        seen.add(key)
        out.append((text, url))
    return out


def _extract_hf_doc_search_results(text: str, max_links: int) -> List[Tuple[str, str]]:
    """
    hf_doc_search returns markdown with headings like:
      ### Results from [Title](https://...)
    Extract those section links.
    """
    pairs: List[Tuple[str, str]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("### Results from "):
            continue
        links = _extract_markdown_links(line)
        pairs.extend(links)
    pairs = _dedupe_keep_order(pairs)
    return pairs[: max(0, int(max_links))]

def _filter_doc_links(pairs: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
    """Keep only high-signal HF MCP-related doc links."""
    out: List[Tuple[str, str]] = []
    for title, url in pairs:
        t = (title or "").strip()
        u = (url or "").strip()
        if not u.startswith("https://"):
            continue
        if t.lower() in {"or"}:
            continue

        # Prefer doc pages and MCP endpoints/settings/changelog that matter in practice.
        allowed_prefixes = (
            "https://huggingface.co/docs/",
            "https://huggingface.co/settings/mcp",
            "https://huggingface.co/changelog/",
            "https://huggingface.co/mcp",
        )
        if not u.startswith(allowed_prefixes):
            continue

        # Only keep MCP-related docs to avoid semantic-search drift.
        if "mcp" not in u.lower():
            continue

        out.append((t, u))
    return _dedupe_keep_order(out)


def _extract_paper_links(text: str, max_links: int) -> List[Tuple[str, str]]:
    """
    paper_search returns markdown containing:
      ## <title>
      **Link to paper:** [https://hf.co/papers/<id>](https://hf.co/papers/<id>)
    Extract the paper title and canonical hf.co/papers link.
    """
    title: Optional[str] = None
    pairs: List[Tuple[str, str]] = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("## "):
            title = s[len("## ") :].strip()
            continue
        if "Link to paper:" in s:
            links = _extract_markdown_links(s)
            for _t, url in links:
                pairs.append(((title or "HF Paper").strip(), url.strip()))
            title = None
    pairs = _dedupe_keep_order(pairs)
    return pairs[: max(0, int(max_links))]

def _filter_paper_links(pairs: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
    """Keep only late-interaction / visual-doc-retrieval relevant papers."""
    keep_terms = ("colpali", "col-bandit", "colbert", "plaid", "late interaction", "maxsim", "max_sim")
    out: List[Tuple[str, str]] = []
    for title, url in pairs:
        hay = f"{title} {url}".lower()
        if any(term in hay for term in keep_terms):
            out.append((title, url))
    return _dedupe_keep_order(out)


def _extract_space_links(text: str, max_links: int) -> List[Tuple[str, str]]:
    """
    space_search output formats can vary; a safe heuristic is to grab hf.co/spaces links.
    """
    pairs = [(t, u) for (t, u) in _extract_markdown_links(text) if "/spaces/" in u]
    pairs = _dedupe_keep_order(pairs)
    return pairs[: max(0, int(max_links))]


def _replace_autogen_section(bundle_text: str, new_section: str) -> str:
    """
    Replace the section between the marker *lines*.

    Important: the bundle may mention the marker strings elsewhere (e.g. in prose or code spans).
    We only treat markers as active when they appear on their own line.
    """
    start_re = re.compile(rf"^{re.escape(AUTO_START)}\s*$", flags=re.MULTILINE)
    end_re = re.compile(rf"^{re.escape(AUTO_END)}\s*$", flags=re.MULTILINE)

    starts = list(start_re.finditer(bundle_text))
    ends = list(end_re.finditer(bundle_text))
    if not starts or not ends:
        raise RuntimeError(f"Bundle file missing marker lines: {AUTO_START} / {AUTO_END}")

    chosen: Optional[Tuple[re.Match[str], re.Match[str]]] = None
    for s in reversed(starts):
        e = next((m for m in ends if m.start() > s.end()), None)
        if e is not None:
            chosen = (s, e)
            break
    if not chosen:
        raise RuntimeError("Bundle markers are out of order (no END marker after any START marker).")

    s, e = chosen
    start_i = s.end()
    end_i = e.start()
    return bundle_text[:start_i] + "\n" + new_section.rstrip() + "\n" + bundle_text[end_i:]


def build_section(
    client: McpHttpClient,
    *,
    max_doc_links: int,
    max_paper_links: int,
    max_space_links: int,
) -> str:
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    si = client.server_info
    server_line = ""
    if si and (si.name or si.version):
        server_line = f"- MCP server: `{si.name}` `{si.version}` ({si.website_url or client._endpoint})"

    doc_links: List[Tuple[str, str]] = []
    doc_links.extend(
        _extract_hf_doc_search_results(
            client.call_tool("hf_doc_search", {"query": "MCP server", "product": "hub"}),
            max_links=max_doc_links,
        )
    )
    doc_links.extend(
        _extract_hf_doc_search_results(
            client.call_tool("hf_doc_search", {"query": "Spaces as MCP servers", "product": "hub"}),
            max_links=max_doc_links,
        )
    )
    doc_links.extend(
        _extract_hf_doc_search_results(
            client.call_tool("hf_doc_search", {"query": "MCPClient", "product": "huggingface_hub"}),
            max_links=max_doc_links,
        )
    )
    doc_links = _filter_doc_links(doc_links)[:max_doc_links]

    paper_links: List[Tuple[str, str]] = []
    # Queries chosen to track late-interaction + visual doc retrieval evolution.
    for q in ["ColPali", "HPC-ColPali", "Col-Bandit", "2205.09707", "ColBERT late interaction"]:
        paper_links.extend(
            _extract_paper_links(
                client.call_tool(
                    "paper_search",
                    {"query": q, "results_limit": max(3, max_paper_links), "concise_only": True},
                ),
                max_links=max_paper_links,
            )
        )
    paper_links = _filter_paper_links(paper_links)[:max_paper_links]

    space_text = client.call_tool("space_search", {"query": "mcp", "limit": max(10, max_space_links), "mcp": True})
    space_links = _extract_space_links(space_text, max_links=max_space_links)

    lines: List[str] = []
    lines.append(f"_Last refreshed: `{now}`_")
    if server_line:
        lines.append(server_line)
    lines.append("")

    lines.append("### Hugging Face Docs (Auto-Found)")
    if not doc_links:
        lines.append("- (No doc links extracted; check HF MCP server availability.)")
    else:
        for title, url in doc_links:
            lines.append(f"- {title}: {url}")
    lines.append("")

    lines.append("### HF Papers (Auto-Found)")
    if not paper_links:
        lines.append("- (No paper links extracted.)")
    else:
        for title, url in paper_links:
            lines.append(f"- {title}: {url}")
    lines.append("")

    lines.append("### HF Spaces (MCP-Enabled, Auto-Found)")
    if not space_links:
        lines.append("- (No MCP-enabled Spaces extracted for query `mcp`.)")
    else:
        for title, url in space_links:
            lines.append(f"- {title}: {url}")
    lines.append("")

    lines.append("Notes:")
    lines.append("- The auto-section is intentionally link-only (no long excerpts) to avoid bloating the SSOT.")
    lines.append("- If results look odd, rerun with `--dry-run --debug` and inspect tool raw output locally.")
    return "\n".join(lines).rstrip() + "\n"


def parse_args(argv: List[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Refresh HF MCP section in SSOT docs bundle via Hugging Face MCP server.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument(
        "--bundle",
        default="SSOT_DOCS_BUNDLE_HF_MCP_MILVUS.md",
        help="Path to the docs bundle markdown file.",
    )
    p.add_argument(
        "--endpoint",
        default="https://huggingface.co/mcp",
        help="Hugging Face MCP server Streamable HTTP endpoint.",
    )
    p.add_argument(
        "--hf-token",
        default="",
        help="Hugging Face token (prefer env HF_TOKEN instead).",
    )
    p.add_argument("--dry-run", action="store_true", help="Do not write; just print status.")
    p.add_argument("--debug", action="store_true", help="Print additional debug (no secrets).")
    p.add_argument("--max-doc-links", type=int, default=12, help="Max doc links to include.")
    p.add_argument("--max-paper-links", type=int, default=10, help="Max paper links to include.")
    p.add_argument("--max-space-links", type=int, default=10, help="Max space links to include.")
    return p.parse_args(argv)


def main(argv: List[str]) -> int:
    args = parse_args(argv)
    bundle_path = args.bundle
    if not os.path.exists(bundle_path):
        print(f"ERROR: bundle file not found: {bundle_path}", file=sys.stderr)
        return 2

    hf_token_opt: Optional[str] = (args.hf_token or "").strip() or (os.environ.get("HF_TOKEN") or "").strip()
    if not hf_token_opt:
        # Tokenless access may work for public docs, but is more likely to hit auth/rate limits.
        # Keep going so CI/local runs can still refresh opportunistically.
        print(
            "WARN: HF_TOKEN not set. Proceeding unauthenticated; refresh may fail due to auth/rate limits.",
            file=sys.stderr,
        )
        hf_token_opt = None

    client = McpHttpClient(endpoint=args.endpoint, hf_token=hf_token_opt)
    client.initialize()

    new_section = build_section(
        client,
        max_doc_links=int(args.max_doc_links),
        max_paper_links=int(args.max_paper_links),
        max_space_links=int(args.max_space_links),
    )

    with open(bundle_path, "r", encoding="utf-8") as f:
        old = f.read()
    updated = _replace_autogen_section(old, new_section)

    if args.dry_run:
        print(f"[Dry Run] Would update {bundle_path} ({len(old)} bytes -> {len(updated)} bytes).")
        if args.debug:
            print("--- BEGIN GENERATED SECTION ---")
            print(new_section.rstrip())
            print("--- END GENERATED SECTION ---")
        return 0

    with open(bundle_path, "w", encoding="utf-8") as f:
        f.write(updated)
    print(f"Updated {bundle_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
