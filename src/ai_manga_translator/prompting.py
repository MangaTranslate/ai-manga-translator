"""Cross-page manga dialogue context prompt assembly and structured response parsing."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Bubble:
    """Single text bubble or caption on a manga page."""

    bubble_id: str
    text: str
    speaker: str | None = None
    kind: str = "dialogue"
    translated_text: str | None = None
    box: tuple[float, float, float, float] | None = None


@dataclass(frozen=True)
class PageContext:
    """Ordered speech bubbles for one chapter page."""

    page_number: int
    bubbles: tuple[Bubble, ...]
    summary: str | None = None


@dataclass(frozen=True)
class AssembledPrompt:
    """Deterministic prompt bundle ready for an LLM/VLM manga translator."""

    system_prompt: str
    user_prompt: str
    expected_ids: tuple[str, ...]
    included_history_count: int
    truncated_history_count: int
    estimated_tokens: int


@dataclass
class PromptAssembler:
    """Assemble token-budgeted cross-page context prompts for manga chapters."""

    source_lang: str = "ja"
    target_lang: str = "en"
    max_history_turns: int = 12
    max_context_chars: int = 2400
    honorific_policy: str = "preserve"
    extra_instructions: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if self.honorific_policy not in {"preserve", "localize", "strip"}:
            raise ValueError("honorific_policy must be one of: preserve, localize, strip")
        if self.max_history_turns < 0 or self.max_context_chars < 0:
            raise ValueError("max_history_turns and max_context_chars must be non-negative")

    def assemble(
        self,
        current_page: PageContext,
        previous_pages: Sequence[PageContext] = (),
        glossary: Sequence[tuple[str, str]] = (),
    ) -> AssembledPrompt:
        policy_guidance = {
            "preserve": "Preserve Japanese/Korean honorifics in romanized form (e.g. -san, -kun, -senpai, oppa).",
            "localize": "Adapt Japanese/Korean honorifics naturally to target-language register.",
            "strip": "Do not keep romanized source honorific suffixes; use natural target-language names only.",
        }[self.honorific_policy]

        sys_lines = [
            f"You are a professional manga and comic translator ({self.source_lang} -> {self.target_lang}).",
            "Translate each speech bubble concisely so it fits naturally inside a comic speech balloon.",
            policy_guidance,
            "Return strictly a JSON object mapping each bubble_id to its translated string.",
        ]
        sys_lines.extend(self.extra_instructions)
        system_prompt = "\n".join(sys_lines)

        # Collect prior dialogue turns from most recent to oldest within turn & char budgets.
        all_prior: list[str] = []
        for pg in previous_pages:
            for b in pg.bubbles:
                speaker_tag = f"[{b.speaker}] " if b.speaker else ""
                rendered = (
                    f"P{pg.page_number}/{b.bubble_id} {speaker_tag}{b.text} => {b.translated_text}"
                    if b.translated_text
                    else f"P{pg.page_number}/{b.bubble_id} {speaker_tag}{b.text}"
                )
                all_prior.append(rendered)

        selected_rev: list[str] = []
        char_used = 0
        for line in reversed(all_prior):
            if len(selected_rev) >= self.max_history_turns:
                break
            if char_used + len(line) + 1 > self.max_context_chars:
                break
            selected_rev.append(line)
            char_used += len(line) + 1
        selected_history = list(reversed(selected_rev))
        truncated_count = len(all_prior) - len(selected_history)

        sections: list[str] = []
        if glossary:
            g_lines = [f"- {src} => {tgt}" for src, tgt in glossary]
            sections.append("## Character & Term Glossary\n" + "\n".join(g_lines))

        if selected_history:
            sections.append("## Previous Dialogue Context\n" + "\n".join(selected_history))

        payload_items = [
            {
                "bubble_id": b.bubble_id,
                "kind": b.kind,
                **({"speaker": b.speaker} if b.speaker else {}),
                "text": b.text,
            }
            for b in current_page.bubbles
        ]
        sections.append(
            f"## Page {current_page.page_number} Bubbles to Translate\n"
            + json.dumps(payload_items, ensure_ascii=False, indent=2)
        )
        user_prompt = "\n\n".join(sections)
        estimated_tokens = math.ceil((len(system_prompt) + len(user_prompt)) / 4)

        return AssembledPrompt(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            expected_ids=tuple(b.bubble_id for b in current_page.bubbles),
            included_history_count=len(selected_history),
            truncated_history_count=truncated_count,
            estimated_tokens=estimated_tokens,
        )


_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


def parse_structured_response(raw_text: str, expected_ids: Sequence[str]) -> dict[str, str]:
    """Parse a JSON bubble-id -> translation mapping and enforce exact ID coverage."""
    candidate = raw_text.strip()
    fence = _FENCE_RE.search(candidate)
    if fence:
        candidate = fence.group(1).strip()
    parsed: Any = json.loads(candidate)
    if not isinstance(parsed, dict):
        raise ValueError("Translation response must be a JSON object mapping bubble_id to string.")

    expected_set = set(expected_ids)
    actual_set = set(parsed.keys())
    missing = sorted(expected_set - actual_set)
    if missing:
        raise ValueError(f"Missing bubble_id translations: {', '.join(missing)}")

    result: dict[str, str] = {}
    for bid in expected_ids:
        val = parsed[bid]
        if not isinstance(val, str):
            raise ValueError(f"Translation for '{bid}' must be a string.")
        result[bid] = val.strip()
    return result
