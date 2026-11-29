"""Optional LLM-backed NLU (Ollama Cloud / Groq) with deterministic fallback."""
from __future__ import annotations

import json
import logging
import os
from typing import Optional

import httpx

from .nlu import GSRTC_CITIES, ParsedQuery, _extract_time_window, parse_utterance

logger = logging.getLogger("yatra_vani.llm_nlu")

SYSTEM_PROMPT = """You are a transit NLU parser for Ahmedabad (AMTS/Janmarg BRTS city buses) and Gujarat (GSRTC intercity buses).
Extract the user's journey from Hindi, Gujarati, Hinglish, or English into STRICT JSON ONLY:
{
  "origin": string or null,
  "destination": string or null,
  "mode_hint": "ahmedabad" | "gsrtc" | "auto",
  "time_window": "now" | "morning" | "afternoon" | "evening" | "night" | null,
  "is_correction": boolean
}
Rules:
1. Transliterate all Gujarati/Hindi place names into standard English spelling (e.g. "મણીનગર"->"Maninagar", "કાલુપુર"->"Kalupur", "ગીતા મંદિર"->"Geeta Mandir", "ભુજ"->"Bhuj", "અમદાવાદ"->"Ahmedabad", "લાલ દરવાજા"->"Lal Darwaja", "પાલડી"->"Paldi").
2. If the user only says where they want to go (e.g. "મને મણીનગર જાઉં છે"), set origin=null and destination="Maninagar".
3. Only use prev_origin/prev_destination if carry_over is true OR the user is correcting a previous slot (e.g. "Rajkot nahi, Surat").
4. Use "gsrtc" if travelling between cities (Bhuj, Rajkot, Surat, Vadodara, etc.); "ahmedabad" for city stops; else "auto".
Output ONLY valid JSON, no markdown."""

PROVIDERS = {
    "ollama": {
        "url": os.getenv("OLLAMA_BASE_URL", "https://ollama.com/v1") + "/chat/completions",
        "env_key": "OLLAMA_API_KEY",
        "model": os.getenv("OLLAMA_MODEL", "glm-5.3-flash"),
    },
    "groq": {
        "url": "https://api.groq.com/openai/v1/chat/completions",
        "env_key": "GROQ_API_KEY",
        "model": os.getenv("GROQ_NLU_MODEL", "openai/gpt-oss-20b"),
    },
}


def nlu_status() -> dict:
    return {
        "deterministic": True,
        "ollama_key_set": bool(os.getenv("OLLAMA_API_KEY", "").strip()),
        "ollama_model": PROVIDERS["ollama"]["model"],
        "groq_key_set": bool(os.getenv("GROQ_API_KEY", "").strip()),
        "groq_model": PROVIDERS["groq"]["model"],
    }


def parse_with_nlu_provider(
    text: str,
    provider: str = "deterministic",
    prev_origin: Optional[str] = None,
    prev_destination: Optional[str] = None,
    carry_over: bool = False,
) -> tuple[ParsedQuery, str]:
    """Parse utterance using selected NLU provider, falling back to deterministic NLU."""
    if provider not in PROVIDERS:
        return parse_utterance(text, prev_origin, prev_destination, carry_over), "deterministic"

    cfg = PROVIDERS[provider]
    api_key = os.getenv(cfg["env_key"], "").strip()
    if not api_key:
        logger.info("%s not set; falling back to deterministic NLU", cfg["env_key"])
        return parse_utterance(text, prev_origin, prev_destination, carry_over), "deterministic (key not set)"

    user_msg = json.dumps(
        {
            "utterance": text,
            "prev_origin": prev_origin,
            "prev_destination": prev_destination,
            "carry_over": carry_over,
        },
        ensure_ascii=False,
    )

    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                cfg["url"],
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": cfg["model"],
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": user_msg},
                    ],
                    "temperature": 0,
                    "response_format": {"type": "json_object"},
                },
            )
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            data = json.loads(content)

        origin = data.get("origin") or None
        dest = data.get("destination") or None
        mode_hint = data.get("mode_hint") or "auto"
        is_corr = bool(data.get("is_correction", False))
        tw, after_t, before_t = _extract_time_window(data.get("time_window") or text)

        if mode_hint == "auto":
            if (dest in GSRTC_CITIES and dest != "Ahmedabad") or (origin in GSRTC_CITIES and origin != "Ahmedabad"):
                mode_hint = "gsrtc"
            elif origin or dest:
                mode_hint = "ahmedabad"

        missing = []
        if not origin:
            missing.append("origin")
        if not dest:
            missing.append("destination")

        return (
            ParsedQuery(
                raw_text=text,
                origin=origin,
                destination=dest,
                mode_hint=mode_hint,
                time_window=tw,
                after_time=after_t,
                before_time=before_t,
                is_correction=is_corr,
                missing_slots=missing,
            ),
            f"{provider}:{cfg['model']}",
        )
    except Exception as exc:
        logger.warning("LLM NLU (%s) failed (%s); falling back to deterministic NLU", provider, exc)
        return parse_utterance(text, prev_origin, prev_destination, carry_over), "deterministic (fallback)"
