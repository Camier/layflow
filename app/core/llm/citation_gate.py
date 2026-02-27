"""Citation validation and repair for ChatService.

This module handles citation integrity validation and automatic repair
for workflow-mode LLM responses with evidence ledgers.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, cast

from app.core.config import settings
from app.core.logging import logger


def should_enable_citation_gate(is_workflow: bool) -> bool:
    """Check if citation integrity gate should be enabled.

    Args:
        is_workflow: Whether this is a workflow context

    Returns:
        True if citation gate should be enabled
    """
    return bool(
        getattr(settings, "rag_citation_integrity_gate_enabled", False)
    ) and bool(is_workflow)


def is_citation_gate_active(
    citation_gate_enabled: bool,
    evidence_ledger: Any,
) -> bool:
    """Check if citation gate is active for this request.

    The gate is only meaningful when we have a ledger injected.

    Args:
        citation_gate_enabled: Whether gate is enabled in settings
        evidence_ledger: Evidence ledger (may be None)

    Returns:
        True if gate should be active
    """
    return bool(citation_gate_enabled and evidence_ledger is not None)


def validate_citations_in_text(
    text: str,
    evidence_ledger: Any,
) -> tuple[bool, List[str], List[str], List[str]]:
    """Validate citations in text against evidence ledger.

    Args:
        text: Text to validate
        evidence_ledger: Evidence ledger to validate against

    Returns:
        Tuple of (is_valid, cited_ids, unknown_ids, uncited_ids)
    """
    from app.retrieval.citation_integrity import validate_citations

    report = validate_citations(text=text, ledger=evidence_ledger)
    return report.ok, report.cited_ids, report.unknown_ids, report.uncited_ids


async def repair_citations_once(
    client: Any,
    model_name: str,
    text: str,
    unknown_ids: List[str],
    evidence_ledger: Any,
    send_messages: List[Dict[str, Any]],
    temperature: float,
    max_length: int,
    top_p: float,
) -> str:
    """Attempt to repair citations in text with a single LLM call.

    Args:
        client: OpenAI client
        model_name: Model identifier
        text: Text to repair
        unknown_ids: List of unknown evidence IDs detected
        evidence_ledger: Evidence ledger with valid IDs
        send_messages: Original messages for context
        temperature: Temperature parameter
        max_length: Max tokens parameter
        top_p: Top-p parameter

    Returns:
        Repaired text
    """
    from app.core.llm.param_normalizers import build_optional_openai_args

    allowed_ids = [
        it.evidence_id
        for it in (evidence_ledger.items if evidence_ledger else [])
    ]
    allowed = ", ".join(allowed_ids[:60])

    repair_prompt = (
        "Rewrite the assistant DRAFT below into a final, citation-grade academic answer.\n"
        "Constraints:\n"
        f"- You may ONLY cite evidence ids that exist in the Evidence Ledger: {allowed}\n"
        "- Do NOT invent new evidence ids.\n"
        "- If a claim cannot be supported by the provided evidence, remove it or mark it as uncertain.\n"
        "- Keep the structure (sections, tables/formulas) if present, but fix citations.\n"
        f"- Unknown ids detected in DRAFT: {unknown_ids}\n\n"
        "Return ONLY the rewritten answer text (no JSON, no meta commentary).\n\n"
        "DRAFT:\n"
        f"{text}"
    )

    repair_messages = list(send_messages) + [
        {"role": "user", "content": repair_prompt}
    ]

    optional_args = build_optional_openai_args(
        model_name=model_name,
        temperature=temperature,
        max_length=max_length,
        top_p=top_p,
    )

    repaired = await client.chat.completions.create(
        model=model_name,
        messages=cast(Any, repair_messages),
        stream=False,
        **optional_args,
    )

    try:
        msg = repaired.choices[0].message
        return str(getattr(msg, "content", "") or "")
    except Exception:
        return str(getattr(repaired, "choices", "") or "")


async def run_citation_gate(
    client: Any,
    model_name: str,
    draft_text: str,
    evidence_ledger: Any,
    send_messages: List[Dict[str, Any]],
    temperature: float,
    max_length: int,
    top_p: float,
) -> str:
    """Run the full citation integrity gate pipeline.

    This validates citations and attempts repairs up to the configured
    maximum number of attempts.

    Args:
        client: OpenAI client
        model_name: Model identifier
        draft_text: Initial draft text from LLM
        evidence_ledger: Evidence ledger to validate against
        send_messages: Original messages for context
        temperature: Temperature parameter
        max_length: Max tokens parameter
        top_p: Top-p parameter

    Returns:
        Final validated text with unknown citations stripped
    """
    max_repairs = int(
        getattr(settings, "rag_citation_integrity_gate_max_repairs", 1)
    )

    final_text = draft_text

    # Attempt repairs
    for _attempt in range(max(0, max_repairs)):
        is_valid, _, unknown_ids, _ = validate_citations_in_text(
            final_text, evidence_ledger
        )
        if is_valid:
            break

        final_text = await repair_citations_once(
            client=client,
            model_name=model_name,
            text=final_text,
            unknown_ids=unknown_ids,
            evidence_ledger=evidence_ledger,
            send_messages=send_messages,
            temperature=temperature,
            max_length=max_length,
            top_p=top_p,
        )

    # Final hard guarantee: strip any remaining unknown ids
    is_valid, _, unknown_ids, _ = validate_citations_in_text(
        final_text, evidence_ledger
    )
    if not is_valid:
        for uid in unknown_ids:
            final_text = final_text.replace(f"[{uid}]", "")
        logger.warning(
            f"Citation gate stripped {len(unknown_ids)} unknown evidence ids: {unknown_ids}"
        )

    return final_text


def format_final_text_payload(
    text: str,
    message_id: Optional[str],
    is_workflow: bool,
) -> str:
    """Format the final text payload for emission.

    Args:
        text: Text content
        message_id: Message ID
        is_workflow: Whether this is workflow mode

    Returns:
        Formatted payload string
    """
    payload = json.dumps(
        {"type": "text", "data": text, "message_id": message_id}
    )
    return payload if is_workflow else f"data: {payload}\n\n"


class CitationGateProcessor:
    """Processor for citation integrity gate in streaming responses."""

    def __init__(
        self,
        client: Any,
        model_name: str,
        evidence_ledger: Any,
        send_messages: List[Dict[str, Any]],
        temperature: float,
        max_length: int,
        top_p: float,
        message_id: Optional[str] = None,
        is_workflow: bool = False,
    ):
        self.client = client
        self.model_name = model_name
        self.evidence_ledger = evidence_ledger
        self.send_messages = send_messages
        self.temperature = temperature
        self.max_length = max_length
        self.top_p = top_p
        self.message_id = message_id
        self.is_workflow = is_workflow

        self.assistant_text_chunks: List[str] = []
        self.thinking_content: List[str] = []

    def buffer_chunk(self, delta_text: Optional[str], reasoning: Optional[str] = None) -> None:
        """Buffer a streaming chunk for later processing.

        Args:
            delta_text: Text content from chunk
            reasoning: Reasoning content from chunk
        """
        if reasoning:
            self.thinking_content.append(str(reasoning))
        if delta_text:
            self.assistant_text_chunks.append(str(delta_text))

    def get_draft_text(self) -> str:
        """Get the draft text from buffered chunks."""
        return "".join(self.assistant_text_chunks)

    async def process_and_emit(self) -> str:
        """Process buffered text through citation gate and return formatted output.

        Returns:
            Formatted payload for emission
        """
        draft_text = self.get_draft_text()

        final_text = await run_citation_gate(
            client=self.client,
            model_name=self.model_name,
            draft_text=draft_text,
            evidence_ledger=self.evidence_ledger,
            send_messages=self.send_messages,
            temperature=self.temperature,
            max_length=self.max_length,
            top_p=self.top_p,
        )

        return format_final_text_payload(
            final_text, self.message_id, self.is_workflow
        )

    def get_final_response(self, final_text: str) -> List[str]:
        """Get the final response list for persistence.

        Args:
            final_text: Validated final text

        Returns:
            List containing the final text
        """
        return [final_text]
