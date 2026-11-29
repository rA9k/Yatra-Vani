"""Deterministic bilingual (Hindi / Gujarati / Indian English) NLU for Yatra-Vani."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Tuple

# Phonetic / Devanagari / Gujarati / common spelling variants -> canonical GTFS search terms
PLACE_ALIASES: Dict[str, str] = {
    # Major Gujarat cities (GSRTC)
    "amdavad": "Ahmedabad",
    "ahemadabad": "Ahmedabad",
    "ahmedabad": "Ahmedabad",
    "અમદાવાદ": "Ahmedabad",
    "अहमदाबाद": "Ahmedabad",
    "રાજકોટ": "Rajkot",
    "राजकोट": "Rajkot",
    "rajkot": "Rajkot",
    "સુરત": "Surat",
    "सूरत": "Surat",
    "surat": "Surat",
    "વડોદરા": "Vadodara",
    "वडोदरा": "Vadodara",
    "vadodara": "Vadodara",
    "baroda": "Vadodara",
    "બરોડા": "Vadodara",
    "बड़ौदा": "Vadodara",
    "ભુજ": "Bhuj",
    "भुज": "Bhuj",
    "bhuj": "Bhuj",
    "જામનગર": "Jamnagar",
    "जामनगर": "Jamnagar",
    "jamnagar": "Jamnagar",
    "ભાવનગર": "Bhavnagar",
    "भावनगर": "Bhavnagar",
    "bhavnagar": "Bhavnagar",
    "જૂનાગઢ": "Junagadh",
    "जूनागढ़": "Junagadh",
    "junagadh": "Junagadh",
    "ગાંધીનગર": "Gandhinagar",
    "गांधीनगर": "Gandhinagar",
    "gandhinagar": "Gandhinagar",
    "મહેસાણા": "Mehsana",
    "मेहसाणा": "Mehsana",
    "mehsana": "Mehsana",
    "આણંદ": "Anand",
    "आनंद": "Anand",
    "anand": "Anand",
    "નડિયાદ": "Nadiad",
    "नडियाद": "Nadiad",
    "nadiad": "Nadiad",
    "ભરૂચ": "Bharuch",
    "भरूच": "Bharuch",
    "bharuch": "Bharuch",
    "વાપી": "Vapi",
    "वापी": "Vapi",
    "vapi": "Vapi",
    "દ્વારકા": "Dwarka",
    "द्वारका": "Dwarka",
    "dwarka": "Dwarka",
    "સોમનાથ": "Somnath",
    "सोमनाथ": "Somnath",
    "somnath": "Somnath",
    "મોરબી": "Morbi",
    "मोरबी": "Morbi",
    "morbi": "Morbi",
    "પાલનપુર": "Palanpur",
    "पालनपुर": "Palanpur",
    "palanpur": "Palanpur",
    # Major Ahmedabad AMTS / BRTS stops
    "kalupur": "Kalupur",
    "કાલુપુર": "Kalupur",
    "कालूपुर": "Kalupur",
    "paldi": "Paldi",
    "પાલડી": "Paldi",
    "पालडी": "Paldi",
    "lal darwaja": "Lal Darwaja",
    "લાલ દરવાજા": "Lal Darwaja",
    "लाल दरवाजा": "Lal Darwaja",
    "maninagar": "Maninagar",
    "મણિનગર": "Maninagar",
    "મણીનગર": "Maninagar",
    "मणिनगर": "Maninagar",
    "मनीनगर": "Maninagar",
    "geeta mandir": "Geeta Mandir",
    "gita mandir": "Geeta Mandir",
    "ગીતા મંદિર": "Geeta Mandir",
    "गीता मंदिर": "Geeta Mandir",
    "iskcon": "Iskcon",
    "iscon": "Iskcon",
    "ઇસ્કોન": "Iskcon",
    "इस्कॉन": "Iskcon",
    "vastrapur": "Vastrapur",
    "વસ્ત્રાપુર": "Vastrapur",
    "वस्त्रापुर": "Vastrapur",
    "bopal": "Bopal",
    "બોપલ": "Bopal",
    "बोपल": "Bopal",
    "naroda": "Naroda",
    "નરોડા": "Naroda",
    "नरोडा": "Naroda",
    "ranip": "Ranip",
    "રાણીપ": "Ranip",
    "राणीप": "Ranip",
    "sabarmati": "Sabarmati",
    "સાબરમતી": "Sabarmati",
    "साबरमती": "Sabarmati",
    "nehrunagar": "Nehrunagar",
    "nehru nagar": "Nehrunagar",
    "નહેરુનગર": "Nehrunagar",
    "नेहरूनगर": "Nehrunagar",
    "sarangpur": "Sarangpur",
    "સારંગપુર": "Sarangpur",
    "सारंगपुर": "Sarangpur",
    "airport": "Airport",
    "એરપોર્ટ": "Airport",
    "एयरपोर्ट": "Airport",
    "civil hospital": "Civil Hospital",
    "સિવિલ": "Civil Hospital",
    "सिविल": "Civil Hospital",
    "chandkheda": "Chandkheda",
    "ચાંદખેડા": "Chandkheda",
    "चांदखेड़ा": "Chandkheda",
    "vasna": "Vasna",
    "વાસણા": "Vasna",
    "वासणा": "Vasna",
    "shastri nagar": "Shastri Nagar",
    "shivranjani": "Shivranjani",
    "શિવરંજની": "Shivranjani",
    "शिवरंजनी": "Shivranjani",
}

GSRTC_CITIES = {
    "Ahmedabad", "Rajkot", "Surat", "Vadodara", "Bhuj", "Jamnagar",
    "Bhavnagar", "Junagadh", "Gandhinagar", "Mehsana", "Anand", "Nadiad",
    "Bharuch", "Vapi", "Dwarka", "Somnath", "Morbi", "Palanpur",
}


@dataclass
class ParsedQuery:
    raw_text: str
    origin: Optional[str] = None
    destination: Optional[str] = None
    mode_hint: str = "auto"  # "ahmedabad", "gsrtc", or "auto"
    time_window: Optional[str] = None  # "now", "morning", "afternoon", "evening", "night"
    after_time: Optional[str] = None
    before_time: Optional[str] = None
    is_correction: bool = False
    missing_slots: List[str] = field(default_factory=list)


def _normalize_indic_vowels(text: str) -> str:
    """Collapse common Gujarati/Hindi short-vs-long vowel variations for robust matching."""
    return (
        text.replace("ી", "િ")
        .replace("ૂ", "ુ")
        .replace("ई", "इ")
        .replace("ई".replace("ई", "ी"), "ि")
        .replace("ू", "ु")
    )


def _normalize_aliases(text: str) -> str:
    low = text.lower().strip()
    low_norm = _normalize_indic_vowels(low)
    # Sort longer keys first so multi-word names match before single words
    for k in sorted(PLACE_ALIASES.keys(), key=len, reverse=True):
        k_norm = _normalize_indic_vowels(k)
        if k in low:
            low = low.replace(k, f" {PLACE_ALIASES[k]} ")
            low_norm = _normalize_indic_vowels(low)
        elif k_norm in low_norm:
            low = low_norm.replace(k_norm, f" {PLACE_ALIASES[k]} ")
            low_norm = _normalize_indic_vowels(low)
    return re.sub(r"\s+", " ", low).strip()


def _extract_time_window(text: str) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    low = text.lower()
    now_str = datetime.now().strftime("%H:%M:%S")
    if any(w in low for w in ["subah", "morning", "savare", "સવારે", "सुबह"]):
        return "morning", "05:00:00", "11:59:59"
    if any(w in low for w in ["dopahar", "afternoon", "bapore", "બપોરે", "दोपहर"]):
        return "afternoon", "12:00:00", "16:59:59"
    if any(w in low for w in ["shaam", "evening", "sanje", "સાંજે", "शाम"]):
        return "evening", "17:00:00", "20:59:59"
    if any(w in low for w in ["raat", "night", "ratre", "રાત્રે", "रात"]):
        return "night", "20:00:00", "23:59:59"
    if any(w in low for w in ["abhi", "now", "agli", "next", "અત્યારે", "હમણાં", "अभी", "अगली"]):
        return "now", now_str, None
    return None, now_str, None


def _extract_from_to(normalized: str) -> Tuple[Optional[str], Optional[str]]:
    # Patterns: "<origin> se <dest>", "<origin> thi <dest>", "<origin> to <dest>", "<origin> થી <dest>", "<origin> से <dest>"
    patterns = [
        r"([a-zA-Z\s\.]+?)\s+(?:se|thi|to|from|थी|થી|से)\s+([a-zA-Z\s\.]+?)(?:\s+(?:ki|ke|ka|ni|no|nu|mate|liye|wali|bus|gsrtc|amts|brts|kab|kyare|when|next|agli|subah|shaam|raat|abhi|jaane|javu|jana|aayegi|aavse|hai|che|chhe)|$)",
    ]
    for pat in patterns:
        m = re.search(pat, normalized, re.IGNORECASE)
        if m:
            o = _clean_place_phrase(m.group(1))
            d = _clean_place_phrase(m.group(2))
            if o and d and o.lower() != d.lower():
                return o, d

    # Fallback: find known canonical place names in order of appearance
    found: List[Tuple[int, str]] = []
    seen = set()
    for canon in set(PLACE_ALIASES.values()):
        idx = normalized.lower().find(canon.lower())
        if idx != -1 and canon not in seen:
            seen.add(canon)
            found.append((idx, canon))
    found.sort(key=lambda x: x[0])
    if len(found) >= 2:
        return found[0][1], found[1][1]
    if len(found) == 1:
        return found[0][1], None
    return None, None


def _clean_place_phrase(phrase: str) -> str:
    stop_words = {
        "mujhe", "mare", "hu", "main", "i", "want", "go", "from", "bhai", "hello",
        "please", "aaj", "kal", "today", "tomorrow", "bus", "gsrtc", "amts", "brts",
        "કે", "મારે", "હું", "मुझे", "मैं", "जाना", "जानी",
    }
    words = [w for w in phrase.strip(" .,?!").split() if w.lower() not in stop_words]
    return " ".join(words[-3:]).strip()


def parse_utterance(
    text: str,
    prev_origin: Optional[str] = None,
    prev_destination: Optional[str] = None,
    carry_over: bool = False,
) -> ParsedQuery:
    """Parse Hindi/Gujarati/English transit utterance with controlled slot carry-over & corrections."""
    norm = _normalize_aliases(text)
    low = norm.lower()

    is_correction = any(w in low for w in ["nahi", "naa", "change", "badlo", "નહીં", "नहीं", "instead"])
    tw, after_t, before_t = _extract_time_window(text)

    origin, dest = _extract_from_to(norm)

    # Handle "X nahi, Y" / "not X, Y" correction pattern explicitly
    if is_correction:
        corr_m = re.search(
            r"([a-zA-Z\s\.]+?)\s+(?:nahi|naa|નહીં|नहीं)\s*[, ]*\s*([a-zA-Z\s\.]+)",
            norm,
            re.IGNORECASE,
        )
        if corr_m:
            rejected = _clean_place_phrase(corr_m.group(1))
            replacement = _clean_place_phrase(corr_m.group(2))
            if prev_origin and rejected.lower() in prev_origin.lower():
                origin = replacement
                dest = prev_destination
            elif prev_destination and rejected.lower() in prev_destination.lower():
                origin = prev_origin
                dest = replacement
            else:
                origin = prev_origin
                dest = replacement
        elif not dest and origin and prev_origin:
            dest = origin
            origin = prev_origin
    else:
        # If only one place is mentioned with "jaana hai / javu che / jau che / go to", it's the destination
        if origin and not dest and any(
            w in low for w in ["jaana", "jana", "javu", "jvu", "jau", "jao", "go to", "जाना", "जाऊं", "જવું", "જાઉં", "જાવું"]
        ):
            dest = origin
            origin = prev_origin if carry_over else None
        elif carry_over:
            if not origin and prev_origin:
                origin = prev_origin
            if not dest and prev_destination:
                dest = prev_destination

    # Determine feed mode: GSRTC intercity vs Ahmedabad AMTS/BRTS
    mode_hint = "auto"
    if any(w in low for w in ["gsrtc", "volvo", "sleeper", "intercity", "highway", "st bus", "એસટી"]):
        mode_hint = "gsrtc"
    elif any(w in low for w in ["amts", "brts", "janmarg", "city bus", "એએમટીએસ", "બીઆરટીએસ"]):
        mode_hint = "ahmedabad"
    elif dest and dest in GSRTC_CITIES and dest != "Ahmedabad":
        mode_hint = "gsrtc"
    elif origin and origin in GSRTC_CITIES and origin != "Ahmedabad":
        mode_hint = "gsrtc"
    elif origin or dest:
        mode_hint = "ahmedabad"

    missing = []
    if not origin:
        missing.append("origin")
    if not dest:
        missing.append("destination")

    return ParsedQuery(
        raw_text=text,
        origin=origin,
        destination=dest,
        mode_hint=mode_hint,
        time_window=tw,
        after_time=after_t,
        before_time=before_t,
        is_correction=is_correction,
        missing_slots=missing,
    )
