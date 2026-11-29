"""Deterministic bilingual (Hindi / Gujarati / Indian English) NLU for Yatra-Vani."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

# Phonetic / Devanagari / Gujarati / common spelling variants -> canonical GTFS search terms
PLACE_ALIASES: Dict[str, str] = {
    # Landmarks with no stop of that name: map to the nearest real AMTS stop
    "airport": "Hansol",  # SVPI airport is ~1.3 km from Hansol on Airport Road
    "ahmedabad airport": "Hansol",
    "sardar patel airport": "Hansol",
    "એરપોર્ટ": "Hansol",
    "एयरपोर्ट": "Hansol",
    "हवाई अड्डा": "Hansol",
    "हवाई अड्डे": "Hansol",
    "વિમાનમથક": "Hansol",
    "ghatlodia": "Prabhat Chowk",  # Ghatlodia has no stop of that name; Prabhat Chowk is its centre
    "ghatlodiya": "Prabhat Chowk",
    "ઘાટલોડિયા": "Prabhat Chowk",
    "घाटलोडिया": "Prabhat Chowk",
    "thaltej": "Thaltej",
    "થલતેજ": "Thaltej",
    "थलतेज": "Thaltej",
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


_INDIC = "\u0900-\u097F\u0A80-\u0AFF"
IST = timezone(timedelta(hours=5, minutes=30))  # containers run in UTC; buses run on IST
PLACE = rf"[a-zA-Z{_INDIC}\s\.\-']+?"
# Words that end a place phrase (Hindi / Gujarati / English particles, time words, question words)
_TERMS = (
    "ki|ke|ka|ko|ni|no|na|nu|nai|mate|liye|wali|wala|bus|buses|gsrtc|amts|brts|kab|kyare|kitne|"
    "when|next|agli|subah|shaam|raat|abhi|jaane|javu|jana|jaana|jaani|aayegi|aavse|hai|che|chhe|"
    "evening|morning|night|afternoon|now|today|tonight|tomorrow|please|at|after|before|around|by|in|on|the|"
    "jati|jaati|jaata|milegi|malse|kaun|kon|kai|which|timing|time|schedule|"
    "की|के|का|को|तक|जाने|जाना|जानी|जाती|जाता|बस|कब|कौन|वाली|है|अभी|अगली|सुबह|शाम|रात|मिलेगी|"
    "ની|નો|ના|નું|માટે|બસ|ક્યારે|જવું|જવાનું|જાય|છે|સવારે|સાંજે|રાત્રે|અત્યારે|હમણાં|કઈ|કેટલા|મળશે"
)
_END = rf"(?=\s+(?:{_TERMS})(?=[\s?.!,]|$)|\s*[?.!,]|\s*$)"


def _alias_pattern(key: str) -> str:
    if re.search(rf"[{_INDIC}]", key):
        return rf"(?<![{_INDIC}]){re.escape(key)}(?![{_INDIC}])"
    return rf"(?<![a-z]){re.escape(key)}(?![a-z])"


# Short vs long i/u vowel signs are often mixed up in typed or recognised Gujarati and
# Hindi (મણીનગર / મણિનગર). Match every spelling variant of each place name, without
# rewriting the rest of the sentence (particles like "की" must stay intact).
_VOWEL_PAIRS = {"િ": "ી", "ી": "િ", "ુ": "ૂ", "ૂ": "ુ", "ि": "ी", "ी": "ि", "ु": "ू", "ू": "ु"}


def _vowel_variants(key: str) -> set:
    spots = [i for i, ch in enumerate(key) if ch in _VOWEL_PAIRS]
    if not spots or len(spots) > 4:
        return {key}
    out = set()
    for mask in range(1 << len(spots)):
        chars = list(key)
        for bit, i in enumerate(spots):
            if mask >> bit & 1:
                chars[i] = _VOWEL_PAIRS[chars[i]]
        out.add("".join(chars))
    return out


_ALIAS_KEYS = {}
for _k, _v in PLACE_ALIASES.items():
    for _variant in _vowel_variants(_k):
        _ALIAS_KEYS.setdefault(_variant, _v)
_ALIAS_RES = [
    (re.compile(_alias_pattern(k)), v) for k, v in sorted(_ALIAS_KEYS.items(), key=lambda kv: -len(kv[0]))
]


def _normalize_aliases(text: str) -> str:
    low = text.lower().strip()
    # Gujarati often attaches "થી" (from): "અમદાવાદથી" -> "અમદાવાદ થી"
    low = re.sub(r"(?<=[\u0A80-\u0AFF])થી(?=[\s?.!,]|$)", " થી", low)
    # Longer keys first so multi-word names match before single words; whole words only
    # (so "anand" no longer eats the start of "anandnagar")
    for rx, canon in _ALIAS_RES:
        low = rx.sub(f" {canon} ", low)
    return re.sub(r"\s+", " ", low).strip()


def _has_word(low: str, words) -> bool:
    for w in words:
        if re.search(rf"[{_INDIC}]", w):
            if w in low:
                return True
        elif re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", low):
            return True
    return False


def _extract_time_window(text: str) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    low = text.lower()
    now_str = datetime.now(IST).strftime("%H:%M:%S")
    if _has_word(low, ["subah", "morning", "savare", "સવારે", "सुबह"]):
        return "morning", "05:00:00", "11:59:59"
    if _has_word(low, ["dopahar", "afternoon", "bapore", "બપોરે", "दोपहर"]):
        return "afternoon", "12:00:00", "16:59:59"
    if _has_word(low, ["shaam", "sham", "evening", "sanje", "સાંજે", "शाम"]):
        return "evening", "17:00:00", "20:59:59"
    if _has_word(low, ["raat", "night", "tonight", "ratre", "રાત્રે", "रात"]):
        return "night", "20:00:00", "23:59:59"
    if _has_word(low, ["abhi", "now", "agli", "next", "અત્યારે", "હમણાં", "अभी", "अगली"]):
        return "now", now_str, None
    return None, now_str, None


_CONNECT = r"(?:se|thi|to|से|थी|થી|सें)"


def _extract_from_to(normalized: str) -> Tuple[Optional[str], Optional[str]]:
    # (pattern, origin group, destination group). English word order varies, so try explicit
    # "from X to Y" / "to Y from X" before the generic "<origin> se/thi/to <dest>".
    patterns = [
        (rf"(?<![a-z])from\s+({PLACE})\s+to\s+({PLACE}){_END}", 1, 2),
        (rf"(?<![a-z])to\s+({PLACE})\s+from\s+({PLACE}){_END}", 2, 1),
        (rf"({PLACE})\s+{_CONNECT}\s+({PLACE}){_END}", 1, 2),
    ]
    for pat, gi_o, gi_d in patterns:
        for m in re.finditer(pat, normalized, re.IGNORECASE):
            o = _clean_place_phrase(m.group(gi_o))
            d = _clean_place_phrase(m.group(gi_d))
            if o and d and o.lower() != d.lower():
                return o, d

    # Fallback: find known canonical place names in order of appearance
    found: List[Tuple[int, str]] = []
    seen = set()
    for canon in set(PLACE_ALIASES.values()):
        mm = re.search(rf"(?<![a-zA-Z]){re.escape(canon)}(?![a-zA-Z])", normalized)
        if mm and canon not in seen:
            seen.add(canon)
            found.append((mm.start(), canon))
    found.sort(key=lambda x: x[0])
    if len(found) >= 2:
        return found[0][1], found[1][1]
    if len(found) == 1:
        return found[0][1], None
    # Single unknown place before a "go" verb: "थलतेज जाना है", "thaltej javu che"
    m = re.search(rf"({PLACE})\s+(?:jana|jaana|javu|jvu|jau|जाना|जाऊं|જવું|જાઉં|જાવું)", normalized)
    if m:
        place = _clean_place_phrase(m.group(1))
        if place:
            return place, None
    return None, None


_STOP_WORDS = {
    "mujhe", "mare", "maare", "hu", "hun", "main", "mai", "i", "we", "want", "go", "going", "from",
    "bhai", "hello", "hi", "please", "aaj", "kal", "today", "tomorrow", "bus", "buses", "gsrtc",
    "amts", "brts", "to", "the", "a", "an", "is", "are", "next", "when", "how", "do", "does", "get",
    "what", "which", "there", "any", "me", "my", "need", "reach", "can", "take", "will", "for",
    "evening", "morning", "night", "afternoon", "now", "tell", "show", "find", "first", "last",
    "kya", "koi", "mane", "aapde", "mate", "station", "stand", "stop",
    "કે", "મારે", "હું", "મને", "આજે", "કોઈ", "मुझे", "मैं", "हमें", "मेरे", "आज", "कोई", "क्या", "जाना", "जानी",
}


def _clean_place_phrase(phrase: str) -> str:
    words = [w for w in phrase.strip(" .,?!").split() if w.lower() not in _STOP_WORDS]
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

    is_correction = _has_word(low, ["nahi", "nahin", "naa", "change", "badlo", "નહીં", "नहीं", "instead", "not"])
    tw, after_t, before_t = _extract_time_window(text)

    origin, dest = _extract_from_to(norm)

    # Handle "X nahi, Y" / "not X, Y" correction pattern explicitly
    if is_correction:
        corr_m = re.search(
            rf"({PLACE})\s+(?:nahi|nahin|naa|not|નહીં|नहीं)\s*[, ]*\s*({PLACE})(?:\s+(?:{_TERMS}).*)?$",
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
        if origin and not dest and _has_word(low, ["jaana", "jana", "javu", "jvu", "jau", "jao", "go to", "to", "tak", "sudhi", "जाना", "जाऊं", "तक", "જવું", "જાઉં", "જાવું", "સુધી"]):
            dest = origin
            origin = prev_origin if carry_over else None
        elif carry_over:
            # We asked "where to from <prev_origin>?" and the user answered with just one place
            if origin and not dest and prev_origin and not prev_destination and origin != prev_origin:
                origin, dest = prev_origin, origin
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
