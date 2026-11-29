"""Multilingual (Hindi / Gujarati / English) spoken response templates."""
from __future__ import annotations

from typing import List, Optional


def hhmm(t: Optional[str]) -> str:
    """GTFS times can pass 24:00 for after-midnight trips; say them as clock times."""
    if not t:
        return ""
    h, m = int(t[:2]), t[3:5]
    return f"{h % 24:02d}:{m}"


def format_missing_slot_reply(missing: List[str], lang: str, origin: Optional[str], destination: Optional[str]) -> str:
    if "origin" in missing and "destination" in missing:
        if lang == "gu":
            return "તમારે ક્યાંથી ક્યાં જવું છે? જેમ કે, કાલુપુર થી પાલડી અથવા અમદાવાદ થી રાજકોટ."
        if lang == "en":
            return "Where are you travelling from and to? For example, Kalupur to Paldi, or Ahmedabad to Rajkot."
        return "आपको कहाँ से कहाँ जाना है? जैसे, कालूपुर से पालडी, या अहमदाबाद से राजकोट।"

    if "destination" in missing:
        if lang == "gu":
            return f"{origin} થી તમારે ક્યાં જવું છે?"
        if lang == "en":
            return f"Where do you want to go from {origin}?"
        return f"{origin} से आपको कहाँ जाना है?"

    if lang == "gu":
        return f"તમે {destination} ક્યાંથી બેસશો?"
    if lang == "en":
        return f"Where will you board the bus for {destination}?"
    return f"आप {destination} जाने के लिए कहाँ से बैठेंगे?"


def format_no_results_reply(origin: str, destination: str, feed: str, lang: str) -> str:
    label = "GSRTC" if feed == "gsrtc" else "AMTS/BRTS"
    if lang == "gu":
        return f"{origin} થી {destination} માટે સીધી {label} બસ મળી નથી. કૃપા કરીને નજીકનું મોટું સ્ટોપ બોલો."
    if lang == "en":
        return f"No direct {label} route found from {origin} to {destination}. Try a nearby major stop."
    return f"{origin} से {destination} के लिए सीधी {label} बस नहीं मिली। कृपया पास का कोई बड़ा स्टॉप बोलें।"


def format_results_reply(
    origin: str,
    destination: str,
    feed: str,
    lang: str,
    trips_count: int,
    first_dep: Optional[str],
    first_route: Optional[str],
    live_eta_min: Optional[int],
    live_count: int,
    next_day: bool = False,
) -> str:
    dep_short = hhmm(first_dep)
    if feed == "ahmedabad":
        if live_eta_min is not None:
            if lang == "gu":
                return (
                    f"{origin} થી {destination} માટે {live_count} લાઇવ બસ ચાલુ છે. "
                    f"સૌથી નજીકની બસ {first_route} અંદાજે {live_eta_min} મિનિટમાં પહોંચશે."
                )
            if lang == "en":
                buses = "bus is" if live_count == 1 else "buses are"
                mins = "minute" if live_eta_min == 1 else "minutes"
                return (
                    f"{live_count} live {buses} on the way from {origin} to {destination}. "
                    f"Nearest bus on route {first_route} arrives in about {live_eta_min} {mins}."
                )
            return (
                f"{origin} से {destination} के लिए {live_count} लाइव बस चल रही हैं। "
                f"सबसे पास वाली बस रूट {first_route} लगभग {live_eta_min} मिनट में आएगी।"
            )
        if lang == "gu":
            return f"{origin} થી {destination} માટે {trips_count} બસ ટાઇમટેબલમાં છે. આગલી બસ {first_route}, {dep_short} વાગ્યે છે."
        if lang == "en":
            return f"Found {trips_count} bus{'' if trips_count == 1 else 'es'} from {origin} to {destination}{'' if next_day else ' later today'}. Next scheduled bus is route {first_route} at {dep_short}."
        return f"{origin} से {destination} के लिए {trips_count} {'बस' if trips_count == 1 else 'बसें'} मिलीं। अगली बस रूट {first_route}, {dep_short} बजे है।"

    # GSRTC
    if lang == "gu":
        return f"{origin} થી {destination} માટે {trips_count} GSRTC બસ ઉપલબ્ધ છે. આગલી બસ {dep_short} વાગ્યે ઉપડશે."
    if lang == "en":
        return f"Found {trips_count} GSRTC bus{'' if trips_count == 1 else 'es'} from {origin} to {destination}. Next departure is at {dep_short}."
    return f"{origin} से {destination} के लिए {trips_count} GSRTC बसें मिली हैं। अगली बस {dep_short} बजे छूटेगी।"


def format_transfer_reply(t: dict, origin: str, destination: str, lang: str) -> str:
    """One change of bus, said the way a conductor would explain it."""
    r1, r2, x = t["leg1_route"], t["leg2_route"], t["transfer_name"]
    d1, a1, d2, a2 = (hhmm(t[k]) for k in ("departure_time", "transfer_arrival", "transfer_departure", "arrival_time"))
    if lang == "gu":
        return (
            f"{origin} થી {destination} માટે સીધી બસ નથી, પણ એક વાર બસ બદલીને જઈ શકાય. "
            f"{d1} વાગ્યે બસ {r1} લો, {x} પર {a1} વાગ્યે ઊતરો. "
            f"ત્યાંથી {d2} વાગ્યે બસ {r2} લો, {destination} {a2} વાગ્યે પહોંચશો."
        )
    if lang == "en":
        return (
            f"No direct bus from {origin} to {destination}, but you can get there with one change. "
            f"Take route {r1} at {d1} and get off at {x} at {a1}. "
            f"Then take route {r2} at {d2}, reaching {destination} at {a2}."
        )
    return (
        f"{origin} से {destination} की सीधी बस नहीं है, लेकिन एक बार बस बदलकर जा सकते हैं। "
        f"{d1} बजे रूट {r1} लीजिए, {x} पर {a1} बजे उतरिए। "
        f"वहाँ से {d2} बजे रूट {r2} लीजिए, {destination} {a2} बजे पहुँचेंगे।"
    )
