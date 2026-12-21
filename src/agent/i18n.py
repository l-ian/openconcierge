from functools import lru_cache
import json
from pathlib import Path
from typing import Any

LOCALES_DIR = Path(__file__).parent / "locales"
SUPPORTED_LANGUAGES = ("it", "en")
DEFAULT_LANGUAGE = "it"


def normalize_language(language: str | None) -> str:
    """Normalize a language tag to a supported code ('it' or 'en'), defaulting to 'it'."""
    if isinstance(language, str):
        code = language.strip().lower()[:2]
        if code in SUPPORTED_LANGUAGES:
            return code
    return DEFAULT_LANGUAGE


@lru_cache(maxsize=len(SUPPORTED_LANGUAGES))
def load_locale(language: str | None) -> dict[str, Any]:
    """Load and cache a locale JSON catalog from src/agent/locales/."""
    code = normalize_language(language)
    path = LOCALES_DIR / f"{code}.json"
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _lookup(catalog: dict[str, Any], dotted_key: str) -> Any:
    current: Any = catalog
    for part in dotted_key.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def t(language: str | None, key: str, **kwargs: Any) -> Any:
    """Resolve a dotted translation key for the given language and format placeholders."""
    value = _lookup(load_locale(language), key)
    if value is None:
        value = _lookup(load_locale(DEFAULT_LANGUAGE), key)
    if value is None:
        raise KeyError(f"Missing translation key: {key}")
    if isinstance(value, str) and kwargs:
        return value.format(**kwargs)
    return value
