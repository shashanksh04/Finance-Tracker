import asyncio
import io
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from app.core.config import settings

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
MAX_AUDIO_SECONDS = 120

_model = None
_model_lock = threading.Lock()
# One at a time: a transcription already uses most cores, and this keeps speech
# from starving the shared thread pool that uploads and OCR rely on.
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="whisper")


class SpeechUnavailable(Exception):
    """The speech model could not be loaded or failed to run."""


class InvalidAudio(Exception):
    """The recording cannot be used. The message is safe to show to the user."""


class WhisperService:
    """Local speech-to-text using faster-whisper. Model is loaded lazily on first use."""

    @staticmethod
    def get_model():
        global _model
        if _model is None:
            with _model_lock:
                if _model is None:
                    from faster_whisper import WhisperModel

                    _model = WhisperModel(
                        settings.WHISPER_MODEL,
                        device=settings.WHISPER_DEVICE,
                        compute_type=settings.WHISPER_COMPUTE_TYPE,
                        cpu_threads=settings.WHISPER_CPU_THREADS,
                    )
        return _model

    @staticmethod
    def warmup():
        try:
            WhisperService.get_model()
        except Exception:
            logger.exception("Speech model failed to load; voice input is unavailable until it does")

    @staticmethod
    async def transcribe(data: bytes) -> str:
        """Text spoken in the recording, or "" if there is none. Never blocks the event loop."""
        return await asyncio.get_running_loop().run_in_executor(_executor, _transcribe_sync, data)


def _decode(data: bytes):
    from faster_whisper.audio import decode_audio

    return decode_audio(io.BytesIO(data), sampling_rate=SAMPLE_RATE)


def _transcribe_sync(data: bytes) -> str:
    try:
        model = WhisperService.get_model()
    except Exception as exc:
        raise SpeechUnavailable("speech model failed to load") from exc
    try:
        audio = _decode(data)
    except (ValueError, LookupError, OSError) as exc:  # what the decoder raises for bad or silent files
        raise InvalidAudio("That recording could not be read") from exc
    except Exception as exc:
        raise SpeechUnavailable("audio decoder failed") from exc
    if len(audio) > MAX_AUDIO_SECONDS * SAMPLE_RATE:
        raise InvalidAudio(f"Recordings can be at most {MAX_AUDIO_SECONDS} seconds long")
    try:
        segments, _info = model.transcribe(
            audio,
            language=settings.WHISPER_LANGUAGE or None,
            vad_filter=True,
            condition_on_previous_text=False,
            # One quick pass: the defaults weigh five candidates and may decode unclear
            # audio again up to five times, for no better text on short sentences.
            beam_size=1,
            temperature=0,
            without_timestamps=True,
        )
        return " ".join(seg.text.strip() for seg in segments).strip()
    except Exception as exc:
        raise SpeechUnavailable("transcription failed") from exc
