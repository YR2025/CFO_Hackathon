"""Deterministic zero-LLM language detection & normalization for the CFO Agent."""
from __future__ import annotations

import re
from typing import Literal

from app.core.config import get_settings

LanguageCode = Literal["en", "ar"]

_ARABIC_SCRIPT_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")
_LATIN_LETTER_RE = re.compile(r"[A-Za-z]")


def normalize_language(value: str | None, *, fallback: LanguageCode = "en") -> LanguageCode:
    if not value:
        return fallback
    raw = value.strip().lower()
    if raw.startswith("ar"):
        return "ar"
    if raw.startswith("en"):
        return "en"
    return fallback


def resolve_default_language() -> LanguageCode:
    settings = get_settings()
    return normalize_language(getattr(settings, "cfo_agent_default_language", "en"), fallback="en")


def detect_language(
    text: str | None,
    *,
    default: LanguageCode | None = None,
) -> LanguageCode:
    """
    Deterministically detect 'ar' vs 'en' without calling any LLM.
    - Pure Arabic -> 'ar'
    - Pure English -> 'en'
    - Mixed language -> dominant script wins (ties fall back to configured default)
    - Empty / numeric / unknown -> configured default language
    """
    fallback: LanguageCode = default if default in ("en", "ar") else resolve_default_language()
    if not text or not text.strip():
        return fallback

    ar_count = len(_ARABIC_SCRIPT_RE.findall(text))
    en_count = len(_LATIN_LETTER_RE.findall(text))

    if ar_count == 0 and en_count == 0:
        return fallback
    if ar_count > en_count:
        return "ar"
    if en_count > ar_count:
        return "en"
    return fallback
