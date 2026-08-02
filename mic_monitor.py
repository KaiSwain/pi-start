# ============================================================
# mic_monitor.py — Hear Exactly What The Mic Captured
# ============================================================
# Records raw audio from the configured microphone, saves it to a
# WAV file, and optionally plays it back through the configured
# speaker output.
#
# Why this exists:
#   When wake-word detection or Realtime voice feels unreliable,
#   the fastest sanity check is to listen to the ACTUAL captured
#   audio instead of guessing whether the mic sounds good.
#
# Usage examples:
#   python mic_monitor.py
#       Record 5 seconds, save to assets/sounds/mic_monitor.wav,
#       then play it back immediately.
#
#   python mic_monitor.py --seconds 8
#       Record 8 seconds before playback.
#
#   python mic_monitor.py --no-playback
#       Only save the WAV file; do not play it back.
#
# The script uses the same MIC_DEVICE_INDEX and SPEAKER_DEVICE_INDEX
# values as the main app, so it tests the same hardware path.
# ============================================================
from __future__ import annotations

import argparse
import audioop
import os
import wave
from contextlib import contextmanager
from pathlib import Path

import pyaudio

from config.settings import settings
from core.logger import get_logger
from shared.realtime import CHANNELS, PYAUDIO_FORMAT, SAMPLE_WIDTH, _choose_supported_rate

logger = get_logger("mic-monitor")

# Save captures next to the other project audio artifacts.
OUTPUT_PATH: Path = settings.response_output_path.parent / "mic_monitor.wav"


@contextmanager
def _suppress_stderr():
    """
    Temporarily hide raw ALSA / JACK stderr noise.

    PyAudio can emit low-level Linux audio warnings directly to stderr.
    We silence them for this diagnostic utility so the terminal only
    shows useful capture/playback information.
    """
    real = os.dup(2)
    devnull = os.open(os.devnull, os.O_WRONLY)
    os.dup2(devnull, 2)
    os.close(devnull)
    try:
        yield
    finally:
        os.dup2(real, 2)
        os.close(real)


def _record_audio(seconds: float) -> tuple[bytes, int]:
    """
    Record raw PCM audio from the configured microphone.

    Parameters
    ----------
    seconds : float
        How long to record.

    Returns
    -------
    tuple[bytes, int]
        Raw PCM bytes and the microphone sample rate actually used.
    """
    with _suppress_stderr():
        pa = pyaudio.PyAudio()

    try:
        mic_rate = _choose_supported_rate(
            pa,
            is_input=True,
            device_index=settings.mic_device_index,
        )
        chunk_samples = int(mic_rate * 0.1)  # 100ms chunks
        total_chunks = max(1, int(seconds / 0.1))

        open_kwargs = dict(
            format=PYAUDIO_FORMAT,
            channels=CHANNELS,
            rate=mic_rate,
            input=True,
            frames_per_buffer=chunk_samples,
        )
        if settings.mic_device_index is not None:
            open_kwargs["input_device_index"] = settings.mic_device_index

        with _suppress_stderr():
            stream = pa.open(**open_kwargs)

        try:
            logger.info(
                "Recording %.1fs from mic device %s at %s Hz...",
                seconds,
                settings.mic_device_index,
                mic_rate,
            )

            frames: list[bytes] = []
            for chunk_index in range(total_chunks):
                audio_chunk = stream.read(chunk_samples, exception_on_overflow=False)
                frames.append(audio_chunk)

                # Print rough live levels so you can see if speech is
                # actually stronger than the room noise floor.
                rms = audioop.rms(audio_chunk, SAMPLE_WIDTH)
                peak = audioop.max(audio_chunk, SAMPLE_WIDTH)
                logger.info(
                    "Chunk %02d/%02d — rms=%s peak=%s",
                    chunk_index + 1,
                    total_chunks,
                    rms,
                    peak,
                )

            return b"".join(frames), mic_rate
        finally:
            stream.stop_stream()
            stream.close()
    finally:
        pa.terminate()


def _save_wav(audio_bytes: bytes, sample_rate: int, output_path: Path) -> Path:
    """
    Save raw PCM bytes as a WAV file.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with wave.open(str(output_path), "wb") as wav_file:
        wav_file.setnchannels(CHANNELS)
        wav_file.setsampwidth(SAMPLE_WIDTH)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(audio_bytes)

    logger.info("Saved mic capture to %s", output_path)
    return output_path


def _playback(audio_bytes: bytes, sample_rate: int) -> None:
    """
    Play the recorded mic audio back through the configured speaker.
    """
    with _suppress_stderr():
        pa = pyaudio.PyAudio()

    try:
        speaker_rate = _choose_supported_rate(
            pa,
            is_input=False,
            device_index=settings.speaker_device_index,
        )

        # If speaker hardware uses a different rate than the recording,
        # resample so playback speed/pitch stays correct.
        if speaker_rate != sample_rate:
            audio_bytes, _ = audioop.ratecv(
                audio_bytes,
                SAMPLE_WIDTH,
                CHANNELS,
                sample_rate,
                speaker_rate,
                None,
            )

        chunk_bytes = int(speaker_rate * 0.1) * SAMPLE_WIDTH
        open_kwargs = dict(
            format=PYAUDIO_FORMAT,
            channels=CHANNELS,
            rate=speaker_rate,
            output=True,
            frames_per_buffer=int(speaker_rate * 0.1),
        )
        if settings.speaker_device_index is not None:
            open_kwargs["output_device_index"] = settings.speaker_device_index

        with _suppress_stderr():
            stream = pa.open(**open_kwargs)

        try:
            logger.info(
                "Playing mic capture through speaker device %s at %s Hz...",
                settings.speaker_device_index,
                speaker_rate,
            )
            for offset in range(0, len(audio_bytes), chunk_bytes):
                stream.write(audio_bytes[offset:offset + chunk_bytes])
        finally:
            stream.stop_stream()
            stream.close()
    finally:
        pa.terminate()


def main() -> None:
    """
    Parse CLI args, record from the mic, save, and optionally play back.
    """
    parser = argparse.ArgumentParser(
        description="Record from the configured mic and play back exactly what it captured.",
    )
    parser.add_argument(
        "--seconds",
        type=float,
        default=5.0,
        help="How many seconds to record (default: 5.0)",
    )
    parser.add_argument(
        "--no-playback",
        action="store_true",
        help="Only save the WAV file; do not play it back.",
    )
    args = parser.parse_args()

    audio_bytes, sample_rate = _record_audio(args.seconds)
    _save_wav(audio_bytes, sample_rate, OUTPUT_PATH)

    if not args.no_playback:
        _playback(audio_bytes, sample_rate)

    logger.info("Mic monitor finished.")


if __name__ == "__main__":
    main()
