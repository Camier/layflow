#!/usr/bin/env python3
import argparse
import json
import re
from pathlib import Path


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def collect_ids(outline):
    chapters = []
    sections = []
    subsections = []
    for ch in outline.get("chapters", []) or []:
        if not isinstance(ch, dict):
            continue
        cid = ch.get("chapter_id")
        if cid:
            chapters.append(str(cid))
        for sec in ch.get("sections", []) or []:
            if not isinstance(sec, dict):
                continue
            sid = sec.get("section_id")
            if sid:
                sections.append(str(sid))
            for sub in sec.get("subsections", []) or []:
                if not isinstance(sub, dict):
                    continue
                ssid = sub.get("subsection_id")
                if ssid:
                    subsections.append(str(ssid))
    return chapters, sections, subsections


def lint_outline(outline, min_sources):
    errors = []
    warnings = []

    if not isinstance(outline, dict):
        errors.append(
            {"type": "invalid_outline", "message": "outline must be a JSON object"}
        )
        return errors, warnings

    chapters, sections, subsections = collect_ids(outline)
    all_ids = chapters + sections + subsections

    seen = set()
    dup = set()
    for ident in all_ids:
        if ident in seen:
            dup.add(ident)
        seen.add(ident)
    if dup:
        errors.append({"type": "duplicate_ids", "ids": sorted(dup)})

    bridges = outline.get("_bridges", []) or []
    valid_targets = set(chapters) | set(sections) | set(subsections)
    for i, br in enumerate(bridges):
        if not isinstance(br, dict):
            errors.append(
                {
                    "type": "invalid_bridge",
                    "index": i,
                    "message": "bridge must be object",
                }
            )
            continue
        fr = br.get("from_id")
        to = br.get("to_id")
        if fr and str(fr) not in valid_targets:
            errors.append({"type": "dangling_bridge_from", "index": i, "from_id": fr})
        if to and str(to) not in valid_targets:
            errors.append({"type": "dangling_bridge_to", "index": i, "to_id": to})
        if not br.get("transition"):
            warnings.append({"type": "weak_bridge_transition", "index": i})

    for ch in outline.get("chapters", []) or []:
        if not isinstance(ch, dict):
            continue
        if not ch.get("chapter_opener"):
            warnings.append(
                {"type": "missing_chapter_opener", "chapter_id": ch.get("chapter_id")}
            )
        if not ch.get("chapter_closer"):
            warnings.append(
                {"type": "missing_chapter_closer", "chapter_id": ch.get("chapter_id")}
            )
        for sec in ch.get("sections", []) or []:
            if not isinstance(sec, dict):
                continue
            for sub in sec.get("subsections", []) or []:
                if not isinstance(sub, dict):
                    continue
                sid = sub.get("subsection_id")
                if not sub.get("objective"):
                    warnings.append({"type": "missing_objective", "subsection_id": sid})
                if not (sub.get("questions", []) or []):
                    warnings.append({"type": "missing_questions", "subsection_id": sid})
                if not (sub.get("kb_queries", []) or []):
                    warnings.append(
                        {"type": "missing_kb_queries", "subsection_id": sid}
                    )
                src = sub.get("candidate_sources", []) or []
                if len(src) < min_sources:
                    warnings.append(
                        {
                            "type": "insufficient_sources",
                            "subsection_id": sid,
                            "count": len(src),
                            "min_sources": min_sources,
                        }
                    )

    mermaid = outline.get("mermaid") or outline.get("_mermaid") or ""
    if isinstance(mermaid, str) and mermaid.strip():
        if not mermaid.strip().startswith("graph "):
            errors.append(
                {
                    "type": "invalid_mermaid_header",
                    "message": "mermaid must start with 'graph '",
                }
            )
        id_pattern = re.compile(
            r"\b([A-Za-z_][A-Za-z0-9_\-]*)\b\s*-->\s*\b([A-Za-z_][A-Za-z0-9_\-]*)\b"
        )
        refs = set()
        for a, b in id_pattern.findall(mermaid):
            refs.add(a)
            refs.add(b)
        dangling = sorted(x for x in refs if x not in valid_targets)
        if dangling:
            warnings.append({"type": "mermaid_unknown_ids", "ids": dangling})

    return errors, warnings


def main():
    parser = argparse.ArgumentParser(
        description="Lint thesis micro outline IDs/cross-links/mermaid/bridges/coverage"
    )
    parser.add_argument("--outline", required=True, help="Path to outline JSON")
    parser.add_argument(
        "--min-sources",
        type=int,
        default=3,
        help="Minimum candidate sources per subsection",
    )
    parser.add_argument("--report", default="", help="Optional output JSON report path")
    args = parser.parse_args()

    outline_path = Path(args.outline)
    outline = load_json(outline_path)
    errors, warnings = lint_outline(outline, args.min_sources)
    report = {
        "outline": str(outline_path),
        "errors": errors,
        "warnings": warnings,
        "ok": len(errors) == 0,
    }

    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        Path(args.report).write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    raise SystemExit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
