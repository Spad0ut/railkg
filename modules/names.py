"""Name cleaning, the matching key of an entity name, and kind-word stripping"""

import re
import unicodedata

# functional register labels that look like places
PSEUDO_NAME_BLOCKLIST = {
    "technical change",
    "faisceau pair",
    "faisceau impair",
    "fin de ligne exploitee",
    "valstybes siena",
}

# per-token canonical matching forms; empty = facility word, dropped
CANONICAL_TOKENS = {"saint": "st", "sainte": "st", "ste": "st", "bf": ""}

# generic words dropped before the ERAIL comparison
KIND_WORDS = {"station", "stations", "tunnel", "bridge"}

DEFINITE_SUFFIX = re.compile(r"(terminalen|tunnelen)$")                 # Norwegian definite forms, "the terminal", "the tunnel"
KILOMETRE_PATTERN = re.compile(r"\d+(?:[.,]\d+)?")                      # first number of the name, decimal comma or point
METRE_OFFSET_PATTERN = re.compile(r"(?P<kilometres>\d+)\s*\+\s*(?P<metres>\d+(?:[.,]\d+)?)")    # KM 199+333


def normalize_entity_name(category: str, name: str) -> str | float | None:
    """The matching key of an entity: a kilometre post's kilometre value, else its cleaned name; None when nothing remains"""
    if category == "kilometre post":
        offset = METRE_OFFSET_PATTERN.search(name)
        if offset:
            return round(float(offset["kilometres"]) + float(offset["metres"].replace(",", ".")) / 1000, 5)
        number = KILOMETRE_PATTERN.search(name)
        return float(number.group().replace(",", ".")) if number else None
    return clean_name(name) or None


def clean_name(raw: str) -> str:
    """Diacritics folded, hyphens and dots to spaces, casefolded, tokens canonicalized, Norwegian definite suffixes stripped"""
    folded = "".join(char for char in unicodedata.normalize("NFD", raw) if not unicodedata.combining(char))
    clean = folded.replace("-", " ").replace(".", " ")
    tokens = (CANONICAL_TOKENS.get(token, token) for token in clean.casefold().split())
    return " ".join(DEFINITE_SUFFIX.sub("", token) or token for token in tokens if token)


def strip_kind_words(raw: str) -> str:
    """The cleaned name without its generic words; the cleaned name itself when nothing else remains"""
    cleaned = clean_name(raw)
    return " ".join(token for token in cleaned.split() if token not in KIND_WORDS) or cleaned
