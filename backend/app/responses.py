"""Multilingual (Hindi / Gujarati / English) spoken response templates."""
from __future__ import annotations

from typing import List, Optional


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
) -> str:
    dep_short = first_dep[:5] if first_dep else ""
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
            return f"Found {trips_count} bus{'' if trips_count == 1 else 'es'} from {origin} to {destination} later today. Next scheduled bus is route {first_route} at {dep_short}."
        return f"{origin} से {destination} के लिए {trips_count} {'बस' if trips_count == 1 else 'बसें'} मिलीं। अगली बस रूट {first_route}, {dep_short} बजे है।"

    # GSRTC
    if lang == "gu":
        return f"{origin} થી {destination} માટે {trips_count} GSRTC બસ ઉપલબ્ધ છે. આગલી બસ {dep_short} વાગ્યે ઉપડશે."
    if lang == "en":
        return f"Found {trips_count} GSRTC bus{'' if trips_count == 1 else 'es'} from {origin} to {destination}. Next departure is at {dep_short}."
    return f"{origin} से {destination} के लिए {trips_count} GSRTC बसें मिली हैं। अगली बस {dep_short} बजे छूटेगी।"
