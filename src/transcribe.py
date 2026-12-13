"""
Audio transcription module using Whisper API via Polza and aiohttp.
"""
import base64
import logging
from typing import Optional
import aiohttp

logger = logging.getLogger(__name__)


async def transcribe_audio(
    audio_bytes: bytes,
    api_key: str,
    base_url: str = "https://api.polza.ai/v1",
    model: str = "openai/whisper-large-v3",
) -> Optional[str]:
    """Transcribe raw audio bytes using Whisper API."""
    if not api_key:
        logger.error("Transcription called without POLZA_API_KEY")
        return None

    b64_data = base64.b64encode(audio_bytes).decode("utf-8")
    payload = {
        "model": model,
        "file": b64_data,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    url = f"{base_url.rstrip('/')}/audio/transcriptions"

    try:
        timeout = aiohttp.ClientTimeout(total=45.0)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(url, json=payload, headers=headers) as res:
                if res.status != 200:
                    err_text = await res.text()
                    logger.error(f"Transcription failed: HTTP {res.status} - {err_text}")
                    return None
                data = await res.json()
                return data.get("text", "").strip()
    except Exception as e:
        logger.error(f"Exception during transcription: {e}")
        return None
