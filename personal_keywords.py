"""Local search interests, stored independently of the CV."""
import json
import re
import unicodedata
from pathlib import Path

from analysis_provider import write_json

MAX_KEYWORDS = 24
MAX_KEYWORD_LENGTH = 60


def _path(report: Path) -> Path:
    return report.with_suffix(".keywords.json")


def normalize_keywords(values) -> list[str]:
    if not isinstance(values, list) or len(values) > MAX_KEYWORDS:
        raise ValueError(f"Saisis jusqu’à {MAX_KEYWORDS} mots-clés.")
    by_key = {}
    for value in values:
        if not isinstance(value, str) or any(unicodedata.category(char) in {"Cc", "Cf"} for char in value):
            raise ValueError("Chaque mot-clé doit être un texte sans caractère de contrôle.")
        value = " ".join(unicodedata.normalize("NFC", value).split())
        if not 1 <= len(value) <= MAX_KEYWORD_LENGTH:
            raise ValueError(f"Chaque mot-clé doit contenir 1 à {MAX_KEYWORD_LENGTH} caractères.")
        by_key.setdefault(value.casefold(), value)
    return list(by_key.values())


def read_keywords(report: Path) -> list[str]:
    try:
        return normalize_keywords(json.loads(_path(report).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return []


def save_keywords(report: Path, values) -> list[str]:
    keywords = normalize_keywords(values)
    report.parent.mkdir(parents=True, exist_ok=True)
    write_json(_path(report), keywords)
    return keywords


def keyword_patterns(keywords):
    return [(keyword, re.compile(r"(?<!\w)" + r"\s+".join(map(re.escape, keyword.casefold().split())) + r"(?!\w)")) for keyword in keywords]


def match_keywords(patterns, *texts) -> list[str]:
    if not patterns:
        return []
    text = unicodedata.normalize("NFC", "\n\n".join(str(part or "") for part in texts)).casefold()
    return [keyword for keyword, pattern in patterns if pattern.search(text)]
