"""Offline tests for the Hindi / Gujarati / English parser and transliteration.

Run from the repo root:  python -m backend.tests.test_nlu
(no network, no GTFS download, no API keys needed)
"""
import sys

from backend.app.nlu import parse_utterance
from backend.app.translit import phonetic_key

# (utterance, expected origin, expected destination); "" = must be empty
PARSE_CASES = [
    # Hindi - Devanagari (Chrome hi-IN output) and Hinglish
    ("लाल दरवाजा से मणिनगर की बस", "Lal Darwaja", "Maninagar"),
    ("अहमदाबाद से सूरत की बस", "Ahmedabad", "Surat"),
    ("मुझे कालूपुर से पालडी जाना है", "Kalupur", "Paldi"),
    ("इस्कॉन से नरोडा की अगली बस कब है", "Iskcon", "Naroda"),
    ("मणिनगर जाना है", "", "Maninagar"),
    ("थलतेज से नरोडा", "Thaltej", "Naroda"),
    ("Ahmedabad se Surat ki bus kab hai", "Ahmedabad", "Surat"),
    ("kalupur se paldi jana hai", "Kalupur", "Paldi"),
    # Gujarati - script (Chrome gu-IN output) and roman
    ("લાલ દરવાજા થી મણિનગર ની બસ", "Lal Darwaja", "Maninagar"),
    ("મારે કાલુપુર થી પાલડી જવું છે", "Kalupur", "Paldi"),
    ("અમદાવાદથી રાજકોટ", "Ahmedabad", "Rajkot"),
    ("મણિનગર જવું છે", "", "Maninagar"),
    ("amdavad thi rajkot bus kyare che", "Ahmedabad", "Rajkot"),
    # Indian English (word order varies)
    ("next bus from Iscon to Naroda", "Iskcon", "Naroda"),
    ("How do I get to Maninagar from Kalupur", "Kalupur", "Maninagar"),
    # Landmarks without a stop of that name map to the nearest real stop
    ("Kalupur to airport", "Kalupur", "Hansol"),
    # Long vs short vowel spellings of the same place (from rA9k's change)
    ("લાલ દરવાજા થી મણીનગર ની બસ", "Lal Darwaja", "Maninagar"),
    ("कालूपुर से मनीनगर की बस", "Kalupur", "Maninagar"),
    ("કાલૂપુર થી પાલડી", "Kalupur", "Paldi"),
    ("એરપોર્ટ થી પાલડી", "Hansol", "Paldi"),
    ("मुझे एयरपोर्ट से मणिनगर जाना है", "Hansol", "Maninagar"),
    ("when is the next bus to Rajkot from Ahmedabad", "Ahmedabad", "Rajkot"),
    ("Ahmedabad to Vadodara evening bus", "Ahmedabad", "Vadodara"),
    ("Is there any bus from Bopal to Kalupur in the morning", "Bopal", "Kalupur"),
    ("bus to Rajkot", "", "Rajkot"),
    ("Kalupur to Anandnagar", "Kalupur", "anandnagar"),
]

# Multi-turn: (turn1, turn2, expected origin, expected destination after turn 2)
FOLLOW_UPS = [
    ("मणिनगर जाना है", "कालूपुर से", "Kalupur", "Maninagar"),
    ("कालूपुर से", "पालडी", "Kalupur", "Paldi"),
    ("મણિનગર જવું છે", "લાલ દરવાજા", "Lal Darwaja", "Maninagar"),
    ("I want to go to Naroda", "from Iskcon", "Iskcon", "Naroda"),
]

PHONETIC_PAIRS = [
    ("थलतेज", "Thaltej"), ("मणिनगर", "Maninagar"), ("લાલ દરવાજા", "Lal Darwaja"),
    ("ઇસ્કોન", "Iskcon"), ("वस्त्रापुर", "Vastrapur"), ("ચાંદખેડા", "Chandkheda"),
    ("नवरंगपुरा", "Navrangpura"), ("વાડજ", "Wadaj"), ("શિવરંજની", "Shivranjani"),
]


def main() -> int:
    failures = 0

    def check(ok: bool, label: str) -> None:
        nonlocal failures
        if not ok:
            failures += 1
            print("FAIL", label)

    for text, eo, ed in PARSE_CASES:
        p = parse_utterance(text)
        check((p.origin or "").lower() == eo.lower() and (p.destination or "").lower() == ed.lower(),
              f"{text!r}: got {p.origin!r} -> {p.destination!r}, want {eo!r} -> {ed!r}")

    for t1, t2, eo, ed in FOLLOW_UPS:
        p1 = parse_utterance(t1)
        p2 = parse_utterance(t2, prev_origin=p1.origin, prev_destination=p1.destination, carry_over=bool(p1.missing_slots))
        check(p2.origin == eo and p2.destination == ed,
              f"follow-up {t1!r} + {t2!r}: got {p2.origin!r} -> {p2.destination!r}")

    p = parse_utterance("Maninagar nahi, Paldi", prev_origin="Lal Darwaja", prev_destination="Maninagar")
    check(p.origin == "Lal Darwaja" and p.destination == "Paldi", f"correction: got {p.origin!r} -> {p.destination!r}")

    for indic, latin in PHONETIC_PAIRS:
        check(phonetic_key(indic) == phonetic_key(latin), f"phonetic {indic} vs {latin}")

    # Spoken reply for a journey with one change, and after-midnight clock times
    from backend.app.responses import format_transfer_reply, hhmm
    leg = {"leg1_route": "49-D", "leg2_route": "900-D", "transfer_name": "Paldi", "departure_time": "09:00:00",
           "transfer_arrival": "09:29:00", "transfer_departure": "09:31:00", "arrival_time": "25:04:00"}
    en = format_transfer_reply(leg, "Bopal", "Kalupur", "en")
    check("route 49-D at 09:00" in en and "route 900-D at 09:31" in en and "01:04" in en, f"transfer en: {en}")
    check("બસ બદલીને" in format_transfer_reply(leg, "Bopal", "Kalupur", "gu"), "transfer gu")
    check("बस बदलकर" in format_transfer_reply(leg, "Bopal", "Kalupur", "hi"), "transfer hi")
    check(hhmm("24:15:00") == "00:15", "hhmm after midnight")

    total = len(PARSE_CASES) + len(FOLLOW_UPS) + 1 + len(PHONETIC_PAIRS) + 4
    print(f"{total - failures}/{total} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
