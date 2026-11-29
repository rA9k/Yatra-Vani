"""Zero-key on-server speech-to-text (faster-whisper), the fallback when the browser has no speech recognition."""
from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path
from typing import Optional, Tuple

logger = logging.getLogger("yatra_vani.asr")

WHISPER_MODEL_SIZE = os.getenv("WHISPER_MODEL_SIZE", "base")
INITIAL_PROMPT = (
    "Ahmedabad, Amdavad, Kalupur, Paldi, Maninagar, Lal Darwaja, Geeta Mandir, "
    "Iskcon, Vastrapur, Bopal, Ranip, Sabarmati, GSRTC, AMTS, BRTS, Janmarg, "
    "Rajkot, Surat, Vadodara, Bhuj, Jamnagar, Bhavnagar, Gandhinagar, Mehsana."
)
# Whisper copies the prompt's script and vocabulary, so prime each language with a
# natural question in its own script that contains common stop names.
INITIAL_PROMPTS = {
    "gu": "લાલ દરવાજા થી મણિનગર ની બસ ક્યારે છે? કાલુપુર, પાલડી, ગીતા મંદિર, ઇસ્કોન, વસ્ત્રાપુર, બોપલ, રાણીપ, સાબરમતી, અમદાવાદ થી રાજકોટ, સુરત, વડોદરા.",
    "hi": "लाल दरवाजा से मणिनगर की बस कब है? कालूपुर, पालडी, गीता मंदिर, इस्कॉन, वस्त्रापुर, बोपल, राणिप, साबरमती, अहमदाबाद से राजकोट, सूरत, वडोदरा।",
    "en": INITIAL_PROMPT,
}


def prompt_for(lang: Optional[str]) -> str:
    return INITIAL_PROMPTS.get(lang or "", INITIAL_PROMPT)


class LocalWhisperASR:
    """Lazy-loaded faster-whisper model running locally with zero API keys."""

    def __init__(self, model_size: str = WHISPER_MODEL_SIZE) -> None:
        self.model_size = model_size
        self._model = None
        self._load_error: Optional[str] = None

    def _get_model(self):
        if self._model is not None:
            return self._model
        if self._load_error is not None:
            raise RuntimeError(self._load_error)
        try:
            from faster_whisper import WhisperModel

            logger.info("Loading faster-whisper '%s' (int8, cpu)...", self.model_size)
            self._model = WhisperModel(self.model_size, device="cpu", compute_type="int8")
            logger.info("faster-whisper '%s' ready.", self.model_size)
            return self._model
        except Exception as exc:
            self._load_error = str(exc)
            raise

    def status(self) -> dict:
        return {
            "engine": "faster-whisper",
            "model_size": self.model_size,
            "loaded": self._model is not None,
            "error": self._load_error,
            "requires_api_key": False,
        }

    def transcribe_bytes(self, audio_bytes: bytes, suffix: str = ".webm", lang: Optional[str] = None) -> Tuple[str, str]:
        model = self._get_model()
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(audio_bytes)
            tmp_path = Path(tmp.name)

        try:
            wh_lang = lang if lang in ("hi", "gu", "en") else None
            segments, info = model.transcribe(
                str(tmp_path),
                language=wh_lang,
                initial_prompt=prompt_for(wh_lang),
                vad_filter=True,
                beam_size=3,
            )
            text = " ".join(seg.text.strip() for seg in segments).strip()
            detected_lang = info.language or (wh_lang or "hi")
            return text, detected_lang
        finally:
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass
