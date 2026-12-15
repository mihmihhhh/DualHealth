"""The 12 languages: code, the name each is written in, Qt locale, direction, matching OS locale prefixes."""

from __future__ import annotations

# code -> (own name, QLocale name, right-to-left)
LANGUAGES: dict[str, tuple[str, str, bool]] = {
    "en": ("English", "en_US", False),
    "zh_CN": ("中文（简体）", "zh_CN", False),
    "hi": ("हिन्दी", "hi_IN", False),
    "es": ("Español", "es_ES", False),
    "fr": ("Français", "fr_FR", False),
    "pt": ("Português", "pt_BR", False),
    "ru": ("Русский", "ru_RU", False),
    "bn": ("বাংলা", "bn_BD", False),
    "ja": ("日本語", "ja_JP", False),
    "pl": ("Polski", "pl_PL", False),
    "de": ("Deutsch", "de_DE", False),
    "ar": ("العربية", "ar_EG", True),
}
DEFAULT = "en"


def match_os(locale_name: str) -> str:
    """Map an OS locale ('de_AT', 'pt-BR', 'zh-Hans-CN', 'C') to one of the 12, else English."""
    name = (locale_name or "").replace("-", "_").strip()
    if not name:
        return DEFAULT
    low = name.lower()
    if low.startswith("zh"):
        # Simplified only: Traditional (Hant, TW, HK, MO) has no pack, English is the honest fallback
        return DEFAULT if any(t in low for t in ("hant", "_tw", "_hk", "_mo")) else "zh_CN"
    base = low.split("_")[0]
    return base if base in LANGUAGES and base != "zh" else DEFAULT


def is_rtl(code: str) -> bool:
    return LANGUAGES.get(code, LANGUAGES[DEFAULT])[2]
