"""Lightweight Devanagari / Gujarati -> Latin transliteration and phonetic keys.

Speech engines return Hindi in Devanagari and Gujarati in Gujarati script, while GTFS
stop names are in English. We can't hand-alias all ~6,600 Ahmedabad stops, so we compare a
consonant-skeleton "phonetic key" instead: "थलतेज" -> "thalatej" -> "tltj" == key("Thaltej").
"""
from __future__ import annotations

import re

_GU_START, _GU_END, _DEV_OFFSET = 0x0A80, 0x0AFF, 0x0A80 - 0x0900

_CONS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "ळ": "l", "व": "v",
    "श": "sh", "ष": "sh", "स": "s", "ह": "h",
}
_VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo", "ऋ": "ri",
    "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऍ": "e", "ऑ": "o",
}
_MATRAS = {
    "ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "ृ": "ri",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॅ": "e", "ॉ": "o",
}
_VIRAMA, _NUKTA = "्", "़"
_NASALS = {"ं": "n", "ँ": "n", "ः": "h"}

INDIC_RE = re.compile(r"[ऀ-ॿ઀-૿]")


def has_indic(text: str) -> bool:
    return bool(INDIC_RE.search(text or ""))


def gujarati_to_devanagari(text: str) -> str:
    return "".join(
        chr(ord(c) - _DEV_OFFSET) if _GU_START <= ord(c) <= _GU_END else c for c in text
    )


def to_latin(text: str) -> str:
    """Rough ITRANS-style romanisation (good enough for phonetic matching, not for display)."""
    text = gujarati_to_devanagari(text)
    out = []
    chars = list(text)
    for i, c in enumerate(chars):
        if c in _CONS:
            out.append(_CONS[c])
            nxt = chars[i + 1] if i + 1 < len(chars) else ""
            if nxt == _NUKTA:
                nxt = chars[i + 2] if i + 2 < len(chars) else ""
            if nxt not in _MATRAS and nxt != _VIRAMA:
                out.append("a")  # inherent vowel
        elif c in _MATRAS:
            out.append(_MATRAS[c])
        elif c in _VOWELS:
            out.append(_VOWELS[c])
        elif c in _NASALS:
            out.append(_NASALS[c])
        elif c in (_VIRAMA, _NUKTA):
            continue
        else:
            out.append(c)
    return "".join(out)


def phonetic_key(text: str) -> str:
    """Consonant skeleton used to match spoken names against English stop names."""
    s = to_latin(text).lower() if has_indic(text) else (text or "").lower()
    s = re.sub(r"\(.*?\)", " ", s)
    s = s.replace("ph", "f").replace("w", "v").replace("z", "j").replace("q", "k")
    s = s.replace("x", "ks").replace("c", "k")
    s = re.sub(r"[^a-z]", "", s)
    s = re.sub(r"[aeiouhy]", "", s)
    return re.sub(r"(.)\1+", r"\1", s)
