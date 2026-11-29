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
