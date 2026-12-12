"""Translation quality assurance and formatting validator."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any

from .catalog import COMPLETED_STATUSES, VALID_STATUSES, TranslationCatalog, TranslationEntry

# Matches UE4 FText placeholders like {0}, {IdolName}, printf tokens like %s/%d,
# and Unreal RichTextBlock tags like <Accent>, </>, <img id="btn_a"/>.
PLACEHOLDER_RE = re.compile(r"\{[A-Za-z0-9_]+\}|%(?:\d+\$)?[-+0-9.]*[sdifuxX]")
RICHTEXT_TAG_RE = re.compile(r"</?[A-Za-z0-9_.-]*(?:\s+[^>]*)?/?>")
# Hiragana, Katakana, and CJK Unified Ideographs (Japanese text check).
JAPANESE_CHAR_RE = re.compile(r"[\u3040-\u309F\u30A0-\u30FF\u4E00-\u9FFF]")


@dataclass
class ValidationIssue:
    severity: str  # "error" or "warning"
    code: str
    catalog: str
    key: str
    message: str

    def format(self) -> str:
        return f"[{self.severity.upper()}] ({self.code}) {self.catalog}::{self.key} - {self.message}"


def load_glossary(path: str | Path) -> list[dict[str, Any]]:
    file_path = Path(path)
    if not file_path.exists():
        return []
    raw = json.loads(file_path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        return list(raw.get("terms", []))
    return list(raw)


def _extract_tokens(text: str) -> Counter[str]:
    return Counter(PLACEHOLDER_RE.findall(text))


def _extract_tags(text: str) -> Counter[str]:
    return Counter(RICHTEXT_TAG_RE.findall(text))


@dataclass(frozen=True, slots=True)
class _CompiledGlossaryTerm:
    jp: str
    en: str
    accepted_lower: tuple[str, ...]
    katakana_re: re.Pattern[str] | None


def _compile_glossary(
    glossary_terms: list[dict[str, Any]] | None,
) -> tuple[_CompiledGlossaryTerm, ...]:
    if not glossary_terms:
        return ()
    compiled: list[_CompiledGlossaryTerm] = []
    for term in glossary_terms:
        jp = term.get("jp", "")
        en = term.get("en", "")
        if not (jp and en):
            continue
        aliases = term.get("aliases", [])
        accepted = (en.lower(), *(a.lower() for a in aliases))
        katakana_re = (
            re.compile(rf"(?<![\u30a0-\u30ff]){re.escape(jp)}")
            if "\u30a0" <= jp[0] <= "\u30ff"
            else None
        )
        compiled.append(
            _CompiledGlossaryTerm(
                jp=jp,
                en=en,
                accepted_lower=accepted,
                katakana_re=katakana_re,
            )
        )
    return tuple(compiled)


def validate_entry(
    entry: TranslationEntry,
    catalog_name: str,
    *,
    default_max_line_length: int = 58,
    default_max_lines: int = 3,
    glossary_terms: list[dict[str, Any]] | None = None,
    _compiled_glossary: tuple[_CompiledGlossaryTerm, ...] | None = None,
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    full_key: str | None = None

    def _key() -> str:
        nonlocal full_key
        if full_key is None:
            full_key = f"{entry.namespace}::{entry.key}" if entry.namespace else entry.key
        return full_key

    status = entry.status
    is_completed = status in COMPLETED_STATUSES
    src = entry.source
    dst = entry.target

    if status not in VALID_STATUSES:
        issues.append(
            ValidationIssue(
                severity="error",
                code="INVALID_STATUS",
                catalog=catalog_name,
                key=_key(),
                message=f"Unknown status {status!r}; expected one of {VALID_STATUSES}.",
            )
        )

    if is_completed and not dst.strip():
        if src.strip() or dst != src:
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="EMPTY_TARGET",
                    catalog=catalog_name,
                    key=_key(),
                    message=f"Entry is marked {status!r} but target text is empty.",
                )
            )
        return issues

    if not dst:
        return issues

    # Placeholder parity check (skip regex when neither string can contain a token)
    if "{" in src or "%" in src or "{" in dst or "%" in dst:
        src_tokens = _extract_tokens(src)
        dst_tokens = _extract_tokens(dst)
        if src_tokens != dst_tokens:
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="PLACEHOLDER_MISMATCH",
                    catalog=catalog_name,
                    key=_key(),
                    message=(
                        f"Format placeholders differ: source={dict(src_tokens)}, "
                        f"target={dict(dst_tokens)}."
                    ),
                )
            )

    # RichText tag parity check (skip regex when neither string contains '<')
    has_dst_angle = "<" in dst
    if "<" in src or has_dst_angle:
        src_tags = _extract_tags(src)
        dst_tags = _extract_tags(dst)
        if src_tags != dst_tags:
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="TAG_MISMATCH",
                    catalog=catalog_name,
                    key=_key(),
                    message=f"Rich-text tags differ: source={dict(src_tags)}, target={dict(dst_tags)}.",
                )
            )

    # Residual Japanese text check on completed lines (pure ASCII cannot contain JP chars)
    if is_completed and not dst.isascii() and JAPANESE_CHAR_RE.search(dst):
        issues.append(
            ValidationIssue(
                severity="warning",
                code="RESIDUAL_JAPANESE",
                catalog=catalog_name,
                key=_key(),
                message="Completed translation still contains Japanese characters.",
            )
        )

    # Line length and line count checks (strip rich text tags before measuring visible length)
    max_len = entry.max_length if entry.max_length is not None else default_max_line_length
    max_lines = entry.max_lines if entry.max_lines is not None else default_max_lines

    if max_lines > 0 or max_len > 0:
        visible_target = RICHTEXT_TAG_RE.sub("", dst) if has_dst_angle else dst
        lines = visible_target.replace("\r\n", "\n").split("\n")

        if max_lines > 0 and len(lines) > max_lines:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    code="TOO_MANY_LINES",
                    catalog=catalog_name,
                    key=_key(),
                    message=f"Translation has {len(lines)} lines (limit: {max_lines}).",
                )
            )

        if max_len > 0:
            for idx, line in enumerate(lines, start=1):
                if len(line) > max_len:
                    issues.append(
                        ValidationIssue(
                            severity="warning",
                            code="LINE_TOO_LONG",
                            catalog=catalog_name,
                            key=_key(),
                            message=(
                                f"Line {idx} length is {len(line)} chars (limit: {max_len}): "
                                f"{line!r}"
                            ),
                        )
                    )

    # Optional glossary consistency check
    compiled_glossary = (
        _compiled_glossary
        if _compiled_glossary is not None
        else _compile_glossary(glossary_terms)
    )
    if compiled_glossary and is_completed:
        target_lower: str | None = None
        for term in compiled_glossary:
            if term.jp not in src:
                continue
            # Avoid katakana substring false positives (e.g. ライブ inside ドライブ).
            if term.katakana_re is not None and not term.katakana_re.search(src):
                continue
            if target_lower is None:
                target_lower = dst.lower()
            if not any(candidate in target_lower for candidate in term.accepted_lower):
                issues.append(
                    ValidationIssue(
                        severity="warning",
                        code="GLOSSARY_MISMATCH",
                        catalog=catalog_name,
                        key=_key(),
                        message=(
                            f"Source contains glossary term {term.jp!r}; expected {term.en!r} "
                            f"in English translation."
                        ),
                    )
                )

    return issues


def validate_catalogs(
    catalogs: list[TranslationCatalog],
    *,
    default_max_line_length: int = 58,
    default_max_lines: int = 3,
    glossary_terms: list[dict[str, Any]] | None = None,
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    seen_ids: dict[tuple[str, str], str] = {}
    compiled_glossary = _compile_glossary(glossary_terms)

    for catalog in catalogs:
        name = catalog.category
        for entry in catalog.entries:
            uid = (entry.namespace, entry.key)
            if uid in seen_ids:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="DUPLICATE_KEY",
                        catalog=name,
                        key=f"{entry.namespace}::{entry.key}" if entry.namespace else entry.key,
                        message=f"Duplicate key already defined in catalog {seen_ids[uid]!r}.",
                    )
                )
            else:
                seen_ids[uid] = name

            issues.extend(
                validate_entry(
                    entry,
                    name,
                    default_max_line_length=default_max_line_length,
                    default_max_lines=default_max_lines,
                    _compiled_glossary=compiled_glossary,
                )
            )

    return issues
