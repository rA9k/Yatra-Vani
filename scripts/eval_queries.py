"""End-to-end eval: sends Hindi / Gujarati / English utterances to a RUNNING server.

Usage: python scripts/eval_queries.py   (server on http://127.0.0.1:8000)
Results depend on time of day and live buses, so this is a report, not a pass/fail test.
"""
import json, sys, httpx
sys.stdout.reconfigure(encoding="utf-8")
# (lang, utterance as a speech engine would output it, expected origin, expected destination)
CASES = [
 # --- Hindi, Devanagari (what Chrome hi-IN returns)
 ("hi","लाल दरवाजा से मणिनगर की बस","Lal Darwaja","Maninagar"),
 ("hi","अहमदाबाद से सूरत की बस","Ahmedabad","Surat"),
 ("hi","मुझे कालूपुर से पालडी जाना है","Kalupur","Paldi"),
 ("hi","इस्कॉन से नरोडा की अगली बस कब है","Iskcon","Naroda"),
 ("hi","अहमदाबाद से राजकोट की बस शाम को","Ahmedabad","Rajkot"),
 ("hi","मणिनगर जाना है","","Maninagar"),
 ("hi","गीता मंदिर से वडोदरा","Geeta Mandir","Vadodara"),
 ("hi","राणीप से वस्त्रापुर कौन सी बस जाती है","Ranip","Vastrapur"),
 # --- Hindi, roman / Hinglish
 ("hi","Lal Darwaja se Maninagar ki bus","Lal Darwaja","Maninagar"),
 ("hi","kalupur se paldi jana hai","Kalupur","Paldi"),
 ("hi","Ahmedabad se Surat ki bus kab hai","Ahmedabad","Surat"),
 # --- Gujarati script (what Chrome gu-IN returns)
 ("gu","લાલ દરવાજા થી મણિનગર ની બસ","Lal Darwaja","Maninagar"),
 ("gu","અમદાવાદ થી રાજકોટ બસ ક્યારે છે","Ahmedabad","Rajkot"),
 ("gu","મારે કાલુપુર થી પાલડી જવું છે","Kalupur","Paldi"),
 ("gu","ઇસ્કોન થી નરોડા ની બસ","Iskcon","Naroda"),
 ("gu","અમદાવાદ થી સુરત","Ahmedabad","Surat"),
 ("gu","મણિનગર જવું છે","","Maninagar"),
 ("gu","અમદાવાદથી રાજકોટ","Ahmedabad","Rajkot"),
 # --- Gujarati, roman
 ("gu","kalupur thi paldi ni bus","Kalupur","Paldi"),
 ("gu","amdavad thi rajkot bus kyare che","Ahmedabad","Rajkot"),
 # --- English (what Chrome en-IN returns)
 ("en","next bus from Iscon to Naroda","Iskcon","Naroda"),
 ("en","bus from Kalupur to Paldi","Kalupur","Paldi"),
 ("en","Ahmedabad to Surat bus","Ahmedabad","Surat"),
 ("en","I want to go from Lal Darwaja to Maninagar","Lal Darwaja","Maninagar"),
 ("en","How do I get to Maninagar from Kalupur","Kalupur","Maninagar"),
 ("en","when is the next bus to Rajkot from Ahmedabad","Ahmedabad","Rajkot"),
 ("en","Ahmedabad to Vadodara evening bus","Ahmedabad","Vadodara"),
 ("en","Vastrapur to Airport","Vastrapur","Hansol"),
 # --- stops NOT in the alias list (free-form stop names)
 ("en","Thaltej to Naroda","Thaltej","Naroda"),
 ("hi","थलतेज से नरोडा","Thaltej","Naroda"),
 ("en","Kalupur to Anandnagar","Kalupur","Anandnagar"),
]
c = httpx.Client(base_url="http://127.0.0.1:8000", timeout=60)
ok_parse = ok_ans = 0
for lang, text, eo, ed in CASES:
    d = c.post("/api/query", json={"text": text, "lang": lang}).json()
    p = d["parsed"]; o, de = p.get("origin") or "", p.get("destination") or ""
    parse_ok = (o.lower()==eo.lower() or (not eo and not o)) and de.lower()==ed.lower()
    answered = d["status"] == "ok"
    ok_parse += parse_ok; ok_ans += answered
    print(f"{'PASS' if parse_ok else 'FAIL'} [{lang}] {text!r}\n     parsed: {o!r} -> {de!r} | status={d['status']} feed={d['feed']} trips={len(d['trips'])} live={len(d['live_vehicles'])}\n     reply: {d['reply_text']}")
print(f"\nPARSE {ok_parse}/{len(CASES)}   ANSWERED(status ok) {ok_ans}/{len(CASES)}")

# ---- extra single-turn cases
EXTRA = [
 ("hi","थलतेज से नरोडा","Thaltej","Naroda"),
 ("gu","ઘાટલોડિયા થી મણિનગર","Prabhat Chowk","Maninagar"),
 ("hi","नवरंगपुरा से कालूपुर","Navrangpura","Kalupur"),
 ("gu","વાડજ થી પાલડી ની બસ","Wadaj","Paldi"),
 ("en","Kalupur to Rajkot","Kalupur","Rajkot"),
 ("hi","गीता मंदिर से राजकोट की बस","Geeta Mandir","Vadodara".replace("Vadodara","Rajkot")),
 ("en","bus to Rajkot","","Rajkot"),
 ("gu","અમદાવાદ થી વડોદરા સાંજે","Ahmedabad","Vadodara"),
 ("en","Is there any bus from Bopal to Kalupur in the morning","Bopal","Kalupur"),
]
print("\n==== EXTRA")
for lang, text, eo, ed in EXTRA:
    d = c.post("/api/query", json={"text": text, "lang": lang}).json()
    p = d["parsed"]; o, de = p.get("origin") or "", p.get("destination") or ""
    print(f"[{lang}] {text!r} -> {o!r}->{de!r} status={d['status']} feed={d['feed']} trips={len(d['trips'])} live={len(d['live_vehicles'])}\n     {d['reply_text']}")

print("\n==== MULTI-TURN")
def turn(text, lang, prev):
    body = {"text": text, "lang": lang, "prev_origin": prev.get("o"), "prev_destination": prev.get("d"), "carry_over": prev.get("needs", False)}
    d = c.post("/api/query", json=body).json()
    p = d["parsed"]
    print(f"  [{lang}] {text!r} -> {p['origin']!r}->{p['destination']!r} {d['status']} | {d['reply_text']}")
    return {"o": p["origin"], "d": p["destination"], "needs": d["status"] == "needs_info"}
for convo in [
    [("hi","मणिनगर जाना है"),("hi","कालूपुर से")],
    [("hi","कालूपुर से"),("hi","पालडी")],
    [("gu","મણિનગર જવું છે"),("gu","લાલ દરવાજા")],
    [("en","I want to go to Naroda"),("en","from Iskcon")],
    [("hi","Lal Darwaja se Maninagar"),("hi","Maninagar nahi, Paldi")],
]:
    st = {}
    for lang, t in convo: st = turn(t, lang, st)
    print()
