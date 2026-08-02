# ============================================================
# shared/tts.py — OpenAI Standard Text-to-Speech
# ============================================================
# Uses OpenAI's standard TTS API (POST /v1/audio/speech) for
# simple one-off speech like the alarm and startup message.
#
# This is CHEAP — about $15 per 1 million characters.
# Much cheaper than the Realtime API, so we use this for
# pre-scripted messages and the Realtime API only for live
# voice conversations.
#
# API docs: https://platform.openai.com/docs/guides/text-to-speech
#
# Usage:
#   from shared.tts import speak_text
#   speak_text(settings, "Good morning!")
# ============================================================
from __future__ import annotations

from pathlib import Path  # type-safe file paths

import requests           # HTTP library for the API call

from config.settings import Settings    # type hint
from core.logger import get_logger      # project logger
from devices.speaker import play_mp3   # audio playback

# Logger tagged "tts"
logger = get_logger("tts")


def generate_speech(settings: Settings, text: str, output_path: Path) -> Path:
    """
    Convert text to speech using OpenAI's standard TTS API.

    Sends a POST request to /v1/audio/speech and saves the
    returned MP3 audio to disk.

    Parameters
    ----------
    settings : Settings
        Must have openai_api_key and openai_tts_voice.
    text : str
        The text to convert to speech.
    output_path : Path
        Where to save the .mp3 file.

    Returns
    -------
    Path
        The path to the saved MP3 file.

    Raises
    ------
    RuntimeError
        If the API key is missing or the request fails.
    """
    # Check that the API key exists
    if not settings.openai_api_key:
        raise RuntimeError(
            "OPENAI_API_KEY not set. Add it to your .env file."
        )

    logger.info(
        "Generating speech: '%s' (voice=%s)",
        text[:80], settings.openai_tts_voice,
    )

    # POST to OpenAI's TTS endpoint
    response = requests.post(
        "https://api.openai.com/v1/audio/speech",
        headers={
            "Authorization": f"Bearer {settings.openai_api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": "tts-1",                      # standard quality (fast + cheap)
            "input": text,                          # the words to speak
            "voice": settings.openai_tts_voice,     # e.g. "coral"
            "response_format": "mp3",               # output as MP3
        },
        timeout=30,
    )

    # Check for errors
    if not response.ok:
        raise RuntimeError(
            f"OpenAI TTS failed ({response.status_code}): "
            f"{response.text[:300]}"
        )

    # Make sure the output directory exists
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Write the MP3 bytes to disk
    output_path.write_bytes(response.content)
    logger.info("Saved speech audio to %s", output_path)

    return output_path


def speak_text(settings: Settings, text: str,
               output_path: Path | None = None) -> Path:
    """
    Convert text to speech AND immediately play it.

    Combines generate_speech() + play_mp3() into one call.

    Parameters
    ----------
    settings : Settings
        Application settings.
    text : str
        The text to speak out loud.
    output_path : Path | None
        Where to save the MP3. Defaults to settings.response_output_path.

    Returns
    -------
    Path
        The path to the saved MP3 file.
    """
    # Use the default path if none provided
    target: Path = output_path or settings.response_output_path

    # Generate the audio file
    audio_file: Path = generate_speech(settings, text, target)

    # Play it through the speaker
    play_mp3(audio_file, settings)

    return audio_file
