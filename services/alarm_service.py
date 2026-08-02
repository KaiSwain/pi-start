# ============================================================
# services/alarm_service.py — Daily 7 AM Alarm
# ============================================================
# Runs in a background thread. Sleeps until the configured
# alarm time, then wakes you up with lights + sound.
#
# Alarm sequence:
#   1. Wait until ALARM_TIME (default 07:00).
#   2. Flash lights red (attention-getter).
#   3. Play the alarm sound (OpenAI TTS or local MP3).
#   4. Repeat the sound ALARM_REPEAT_COUNT times.
#   5. Set lights to warm white (nice morning glow).
#   6. Calculate next alarm (tomorrow) and go back to sleep.
#
# TTS is powered by OpenAI's standard TTS API (very cheap,
# ~$15 per 1M characters). NOT the Realtime API.
#
# Usage (called from main.py in a background thread):
#   alarm = AlarmService(settings, lights)
#   alarm.run()   # blocks forever — run in a thread!
# ============================================================
from __future__ import annotations

import time                          # for pauses between alarm repeats
from datetime import datetime        # to check the current time
from pathlib import Path             # type-safe file paths
from typing import Callable

from config.settings import Settings           # configuration
from core.logger import get_logger             # project logger
from core.scheduler import next_daily_occurrence, sleep_until  # time utils
from devices.lights import LightsController    # WLED light control
from devices.speaker import play_mp3          # audio playback
from shared.tts import generate_speech         # OpenAI standard TTS

# Logger tagged "alarm"
logger = get_logger("alarm")


class AlarmService:
    """
    Manages the daily alarm: waits for the right time, then
    triggers lights and sound.

    Parameters
    ----------
    settings : Settings
        Application settings (alarm_time, alarm_text, etc.).
    lights : LightsController
        The WLED light controller instance.
    """

    def __init__(
        self,
        settings: Settings,
        lights: LightsController,
        on_morning_routine_requested: Callable[[], None] | None = None,
    ) -> None:
        """
        Store references to settings and lights.

        Parameters
        ----------
        settings : Settings
            Application settings.
        lights : LightsController
            The WLED light controller.
        """
        self.settings: Settings = settings
        self.lights: LightsController = lights
        self.on_morning_routine_requested = on_morning_routine_requested

    def _prepare_alarm_audio(self) -> Path:
        """
        Get the alarm audio file — local file or OpenAI TTS.

        If ALARM_AUDIO_FILE is set in .env, use that file directly.
        Otherwise, generate speech from ALARM_TEXT using OpenAI's
        standard TTS API (cheap — NOT the Realtime API).

        Returns
        -------
        Path
            Path to the .mp3 file to play.

        Raises
        ------
        RuntimeError
            If the local file doesn't exist or TTS fails.
        """
        # Option A: Use a local audio file if specified
        if self.settings.alarm_audio_file:
            local_file = Path(self.settings.alarm_audio_file).expanduser()

            if not local_file.is_file():
                raise RuntimeError(
                    f"ALARM_AUDIO_FILE not found: {local_file}"
                )

            logger.info("Using local alarm audio: %s", local_file)
            return local_file

        # Option B: Generate speech via OpenAI TTS
        logger.info("Generating alarm audio via OpenAI TTS...")
        alarm_text = (
            self.settings.morning_alarm_text
            if self.settings.morning_routine_enabled
            else self.settings.alarm_text
        )
        return generate_speech(
            self.settings,
            alarm_text,
            self.settings.alarm_output_path,
        )

    def _trigger_alarm(self) -> None:
        """
        Execute the full alarm sequence: lights → sound.

        Steps:
        1. Flash lights red to grab attention.
        2. Prepare the alarm audio (local file or TTS).
        3. Play the alarm sound repeatedly.
        4. Set lights to warm white after alarm.
        """
        # --- Step 1: Flash red lights ---
        logger.info("🔴 Triggering alarm lights...")
        try:
            self.lights.flash_red()
        except Exception as err:
            # Don't crash — the sound should still play
            logger.warning("Failed to set alarm lights: %s", err)

        # --- Step 2: Prepare audio ---
        try:
            audio_file: Path = self._prepare_alarm_audio()
        except Exception as err:
            logger.error("Failed to prepare alarm audio: %s", err)
            return

        # --- Step 3: Play alarm sound repeatedly ---
        repeat_count: int = max(1, self.settings.alarm_repeat_count)
        pause_seconds: float = self.settings.alarm_repeat_pause

        for i in range(repeat_count):
            logger.info("Playing alarm (%d/%d)...", i + 1, repeat_count)
            try:
                play_mp3(audio_file, self.settings)
            except Exception as err:
                logger.error("Alarm playback failed: %s", err)

            # Pause between repeats (not after the last one)
            if i < repeat_count - 1 and pause_seconds > 0:
                time.sleep(pause_seconds)

        # --- Step 4: Hold the room red for wake-up mode ---
        try:
            self.lights.set_red()
        except Exception as err:
            logger.warning("Failed to set morning wake-up lights: %s", err)

        # --- Step 5: Ask the main voice thread to run the supportive
        # morning check-in using the microphone safely.
        if self.settings.morning_routine_enabled and self.on_morning_routine_requested:
            try:
                logger.info("🌅 Requesting supportive morning check-in...")
                self.on_morning_routine_requested()
            except Exception as err:
                logger.warning("Failed to request morning check-in: %s", err)
        else:
            try:
                self.lights.set_warm_white()
            except Exception as err:
                logger.warning("Failed to set post-alarm lights: %s", err)

        logger.info("✅ Alarm sequence complete.")

    def run(self) -> None:
        """
        Main alarm loop — runs forever (background thread).

        Repeatedly:
        1. Calculate the next alarm time.
        2. Sleep until that time.
        3. Trigger the alarm.
        4. Loop back to step 1 (next day).

        Never returns — runs until the process is killed.
        """
        logger.info(
            "⏰ Alarm service started. Daily alarm at %s.",
            self.settings.alarm_time,
        )

        while True:
            # Get the current time
            now: datetime = datetime.now()

            # Calculate when the next alarm should fire
            next_alarm: datetime = next_daily_occurrence(
                now, self.settings.alarm_time,
            )

            logger.info(
                "Next alarm: %s",
                next_alarm.strftime("%Y-%m-%d %H:%M:%S"),
            )

            # Sleep until alarm time (wakes every 30s to re-check clock)
            sleep_until(next_alarm)

            # Time's up — fire the alarm!
            logger.info("⏰ ALARM TIME!")
            self._trigger_alarm()
