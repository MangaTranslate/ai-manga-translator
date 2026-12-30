"""Character glossary and Japanese/Korean honorific consistency validator."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field


@dataclass(frozen=True)
class GlossaryEntry:
    """Authoritative source -> target terminology or character-name mapping."""

    source_term: str
    target_term: str
    aliases: tuple[str, ...] = ()
    case_sensitive: bool = False
    is_character: bool = True


@dataclass(frozen=True)
class ConsistencyIssue:
    """Single glossary, honorific, or artifact violation detected in a translated bubble."""

    bubble_id: str
    code: str
    severity: str
    message: str


@dataclass(frozen=True)
class ConsistencyReport:
    """Chapter-level translation consistency audit report."""

    passed: bool
    total_bubbles: int
    issues: tuple[ConsistencyIssue, ...]
    matched_terms: int
    expected_terms: int

    @property
    def term_coverage(self) -> float:
        if self.expected_terms == 0:
            return 1.0
        return round(self.matched_terms / self.expected_terms, 4)


# Source CJK honorific suffixes mapped to expected romanized patterns in English/Latin output.
SOURCE_HONORIFIC_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("さん", re.compile(r"\b[A-Za-z]+-san\b", re.IGNORECASE)),
    ("くん", re.compile(r"\b[A-Za-z]+-kun\b", re.IGNORECASE)),
    ("君", re.compile(r"\b[A-Za-z]+-kun\b", re.IGNORECASE)),
    ("ちゃん", re.compile(r"\b[A-Za-z]+-chan\b", re.IGNORECASE)),
    ("さま", re.compile(r"\b[A-Za-z]+-sama\b", re.IGNORECASE)),
    ("様", re.compile(r"\b[A-Za-z]+-sama\b", re.IGNORECASE)),
    ("先輩", re.compile(r"\bsenpai\b|\b[A-Za-z]+-senpai\b", re.IGNORECASE)),
    ("せんぱい", re.compile(r"\bsenpai\b|\b[A-Za-z]+-senpai\b", re.IGNORECASE)),
    ("先生", re.compile(r"\bsensei\b|\b[A-Za-z]+-sensei\b", re.IGNORECASE)),
    ("오빠", re.compile(r"\boppa\b", re.IGNORECASE)),
    ("형", re.compile(r"\bhyung\b", re.IGNORECASE)),
    ("누나", re.compile(r"\bnoona\b", re.IGNORECASE)),
    ("언니", re.compile(r"\bunnie\b", re.IGNORECASE)),
    ("선배", re.compile(r"\bsunbae\b|\bsunbaenim\b", re.IGNORECASE)),
)

ROMANIZED_HONORIFIC_RE = re.compile(
    r"(?:-(?:san|kun|chan|sama|senpai|sensei|dono)\b|\b(?:senpai|sensei|oppa|hyung|noona|unnie|sunbae|sunbaenim)\b)",
    re.IGNORECASE,
)

DEFAULT_ARTIFACT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:TODO|FIXME|TBD)\b"),
    re.compile(r"\[(?:TRANSLATE|UNTRANSLATED|PLACEHOLDER)\]", re.IGNORECASE),
    re.compile(r"as an ai(?: language)? model", re.IGNORECASE),
)


@dataclass
class GlossaryValidator:
    """Validate chapter translations for glossary adherence, honorific policy, and LLM artifact leaks."""

    entries: Sequence[GlossaryEntry] = field(default_factory=tuple)
    honorific_policy: str = "preserve"
    forbidden_patterns: Sequence[str] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if self.honorific_policy not in {"preserve", "localize", "strip"}:
            raise ValueError("honorific_policy must be one of: preserve, localize, strip")
        self._compiled_forbidden = tuple(re.compile(p) for p in self.forbidden_patterns)

    def validate(self, pairs: Sequence[Mapping[str, str]]) -> ConsistencyReport:
        """Validate a sequence of `{bubble_id, source, target}` dicts."""
        issues: list[ConsistencyIssue] = []
        expected_terms = 0
        matched_terms = 0

        for idx, pair in enumerate(pairs):
            bid = str(pair.get("bubble_id") or f"b{idx + 1}")
            src = str(pair.get("source") or "")
            tgt = str(pair.get("target") or "")

            if src.strip() and not tgt.strip():
                issues.append(
                    ConsistencyIssue(
                        bubble_id=bid,
                        code="EMPTY_TRANSLATION",
                        severity="error",
                        message="Non-empty source bubble produced an empty translation.",
                    )
                )
                continue

            for rx in DEFAULT_ARTIFACT_PATTERNS + self._compiled_forbidden:
                if rx.search(tgt):
                    issues.append(
                        ConsistencyIssue(
                            bubble_id=bid,
                            code="ARTIFACT_LEAK",
                            severity="error",
                            message=f"Translation contains forbidden placeholder/artifact matching '{rx.pattern}'.",
                        )
                    )

            for entry in self.entries:
                if entry.source_term in src:
                    expected_terms += 1
                    candidates = (entry.target_term, *entry.aliases)
                    haystack = tgt if entry.case_sensitive else tgt.lower()
                    found = any((c if entry.case_sensitive else c.lower()) in haystack for c in candidates)
                    if found:
                        matched_terms += 1
                    else:
                        issues.append(
                            ConsistencyIssue(
                                bubble_id=bid,
                                code="MISSING_GLOSSARY_TERM",
                                severity="error",
                                message=(
                                    f"Source contains '{entry.source_term}', expected '{entry.target_term}'"
                                    + (f" (or aliases {list(entry.aliases)})" if entry.aliases else "")
                                    + " in target."
                                ),
                            )
                        )

            if self.honorific_policy == "preserve":
                for src_suffix, rom_rx in SOURCE_HONORIFIC_PATTERNS:
                    if src_suffix in src and not rom_rx.search(tgt):
                        issues.append(
                            ConsistencyIssue(
                                bubble_id=bid,
                                code="HONORIFIC_DROPPED",
                                severity="warning",
                                message=(
                                    f"Source uses honorific '{src_suffix}' under 'preserve' policy, "
                                    "but romanized honorific is absent in target."
                                ),
                            )
                        )
            elif self.honorific_policy == "strip":
                m = ROMANIZED_HONORIFIC_RE.search(tgt)
                if m:
                    issues.append(
                        ConsistencyIssue(
                            bubble_id=bid,
                            code="HONORIFIC_LEAKED",
                            severity="warning",
                            message=f"Romanized honorific '{m.group(0)}' present under 'strip' policy.",
                        )
                    )

        has_error = any(i.severity == "error" for i in issues)
        return ConsistencyReport(
            passed=not has_error,
            total_bubbles=len(pairs),
            issues=tuple(issues),
            matched_terms=matched_terms,
            expected_terms=expected_terms,
        )
