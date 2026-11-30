# Yatra Vani — Voice-First Public Transit for India

**Yatra Vani** lets commuters ask for live city buses (Ahmedabad AMTS / Janmarg BRTS) and intercity buses (GSRTC) by speaking naturally in **Hindi**, **Gujarati**, or **Indian English**—with **zero API keys required**.

## Quick Start (One Command)

```bash
docker compose up --build
```

Then open **http://localhost:8000** in your browser.

- **No secret keys needed:** Runs 100% locally using on-server `faster-whisper` ASR, Browser Web Speech API, deterministic bilingual NLU, Browser `speechSynthesis`, and live GTFS / GTFS-Realtime feeds from `reclaimchennai/India_GTFS` (`maps.reclaim.city`).
- **Live Data:** Polls real-time Ahmedabad AMTS/Janmarg GPS feeds (`vehicle_positions.pb` & `trip_updates.pb`) and indexes 2,258+ GSRTC intercity routes.

## Local Development (Without Docker)

```bash
# 1. Backend
cd backend
python -m venv .venv
.venv\Scripts\activate   # or source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.app.main:app --reload --port 8000

# 2. Frontend (separate terminal)
cd frontend
npm install
npm run dev
```

## Interface

React + Vite, **shadcn/ui** (Radix) components and Tailwind CSS 4, in a quiet editorial style:
serif headlines (Instrument Serif), Geist / Geist Mono, and **Noto Sans Devanagari + Gujarati**
bundled locally so Hindi and Gujarati render correctly offline.

- The **whole interface switches language** (ગુજરાતી / हिन्दी / English), not just the replies.
- One big mic button (or the **Space** key), a typed fallback, replies read aloud in the chosen
  language. If the device has no Gujarati/Hindi voice installed, it says so and shows the text.
- Live buses heading to your stop, a desaturated map, and the next departures.
- Light and dark mode follow the OS; motion respects `prefers-reduced-motion`.
- Marked `translate="no"` so Chrome doesn't auto-translate the Gujarati UI into English.

## Languages

Speak (or type) in **Hindi**, **Gujarati** or **Indian English**: native script, romanised, or mixed.

| Language | Examples that work |
|---|---|
| Hindi | `लाल दरवाजा से मणिनगर की बस` · `मुझे कालूपुर से पालडी जाना है` · `Ahmedabad se Surat ki bus kab hai` |
| Gujarati | `મારે કાલુપુર થી પાલડી જવું છે` · `અમદાવાદથી રાજકોટ` · `amdavad thi rajkot bus kyare che` |
| English | `next bus from Iskcon to Naroda` · `how do I get to Maninagar from Kalupur` |

Follow-ups and corrections work too: `मणिनगर जाना है` → *"कहाँ से बैठेंगे?"* → `कालूपुर से`, or `Maninagar nahi, Paldi`.
Stop names said in Devanagari/Gujarati script are matched to the English GTFS names phonetically
(`थलतेज` → *Thaltej Gam*), so the app is not limited to a hand-made alias list.

Live buses are only counted if they are on a trip that goes from your stop to your destination
**and haven't passed your stop yet**; the ETA comes from the timetable gap between the bus's
current stop and yours.

## Tests

```bash
python -m backend.tests.test_nlu      # offline parser + transliteration tests (no network)
python scripts/eval_queries.py        # end-to-end report against a running server
```

## Known limitations

- **At most one change of bus.** With no direct bus, the app plans a journey with one change (e.g. Bopal → Sarangpur → Kalupur), only at stops within walking distance (400 m). Two or more changes are not planned.
- Coverage is what the open GTFS has: Ahmedabad AMTS/BRTS (~6,600 stops) and GSRTC (218 city/town stops). Places without a stop of that name map to the nearest real stop (Airport → Hansol, Ghatlodia → Prabhat Chowk).
- Stop names come from the data in English letters, so Gujarati and Hindi replies say them that way.
- Live positions exist only for Ahmedabad AMTS; GSRTC answers are timetable-only.
- Spoken Gujarati replies: if the device has no Gujarati voice (desktop Chrome usually doesn't), the reply is read by the Hindi voice after converting Gujarati script to Devanagari letter by letter. The Browser voice option needs Chrome or Edge. On-server Whisper `base` is weak for Gujarati; set `WHISPER_MODEL_SIZE=small` for better accuracy.
