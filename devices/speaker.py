# ============================================================
# devices/speaker.py — Audio Playback
# ============================================================
# Plays .mp3 files through the Pi's speaker / audio output
# using the `mpg123` command-line player.
#
# Why mpg123?
#   - Lightweight, pre-installed on most Pi images.
#   - Plays MP3 files directly with no Python audio libs needed.
#   - sudo apt install mpg123   (if not already present)
#
# Usage:
#   from devices.speaker import play_mp3
#   play_mp3(Path("assets/sounds/alarm.mp3"))
# ============================================================
from __future__ import annotations

import os
import re
import subprocess      # to run the mpg123 command
from pathlib import Path  # type-safe file paths

import pyaudio

from config.settings import Settings
from core.logger import get_logger  # project logger

# Logger tagged "speaker" — messages show as [speaker]
logger = get_logger("speaker")


def _resolve_mpg123_device(settings: Settings | None) -> str | None:
    if settings is None or settings.speaker_device_index is None:
        return None

    try:
        audio = pyaudio.PyAudio()
        info = audio.get_device_info_by_index(settings.speaker_device_index)
        audio.terminate()
    except Exception as err:
        logger.warning("Failed to inspect speaker device %s: %s", settings.speaker_device_index, err)
        return None

    device_name = str(info.get("name", ""))
    hw_match = re.search(r"\((hw:\d+,\d+)\)", device_name)
    if hw_match:
        return hw_match.group(1)

    if "bcm2835" in device_name.lower():
        return "hw:0,0"

    return None


def play_mp3(file_path: Path, settings: Settings | None = None) -> None:
    """
    Play an MP3 file through the default audio output.

    This function blocks until the audio finishes playing.
    It calls the external `mpg123` program as a subprocess.

    Parameters
    ----------
    file_path : Path
        Absolute or relative path to the .mp3 file.

    Raises
    ------
    subprocess.CalledProcessError
        If mpg123 exits with a non-zero status (file not found,
        audio device busy, etc.).
    FileNotFoundError
        If mpg123 is not installed on the system.

    Example
    -------
    >>> play_mp3(Path("assets/sounds/alarm.mp3"))
    """
    logger.info("Playing audio: %s", file_path)

    command = ["mpg123"]
    audio_device = _resolve_mpg123_device(settings)
    if audio_device:
        command.extend(["-o", "alsa", "-a", audio_device])
        logger.info("Routing mpg123 playback to ALSA device %s", audio_device)

    # Run mpg123 and wait for it to finish.
    # check=True means Python raises an exception if mpg123 fails.
    command.append(str(file_path))
    env = os.environ.copy()
    env.setdefault("JACK_NO_START_SERVER", "1")
    subprocess.run(command, check=True, env=env)

    logger.info("Finished playing: %s", file_path)
