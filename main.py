# ============================================================
# main.py — PiSpace Startup Script
# ============================================================
# This is the ONLY file you run. It starts everything:
#
#   1. Connects to your WLED smart lights.
#   2. Plays an alarm at 7 AM every day (OpenAI TTS + lights).
#   3. Listens for "Hey Chat" → opens a live voice session
#      with GPT → speaks the answer in real-time.
#
# ALL voice features use your SINGLE OpenAI API key:
#   - Alarm TTS uses the standard API (cheap, ~$15/1M chars)
#   - Voice assistant uses the Realtime API (WebSocket, live)
#
# Run on boot:
#   python main.py
#
# Or add to crontab:
#   @reboot cd /home/kaipi/pispace/start && python main.py
#
# Architecture:
#   - ALARM runs in a BACKGROUND THREAD (sleeps until 7 AM).
#   - VOICE ASSISTANT runs on the MAIN THREAD (holds the mic).
#
# File structure:
#   start/
#   ├── main.py                ← YOU ARE HERE (entry point)
#   ├── .env                   ← Your OpenAI API key + settings
#   ├── requirements.txt       ← pip install -r requirements.txt
#   ├── config/
#   │   └── settings.py        ← Loads .env into a Settings object
#   ├── core/
#   │   ├── logger.py          ← Colored logging (console + file)
#   │   └── scheduler.py       ← Time parsing & sleep utilities
#   ├── devices/
#   │   ├── lights.py          ← WLED controller (blue/green/red/off)
#   │   ├── microphone.py      ← Local wake-word detection
#   │   └── speaker.py         ← MP3 playback via mpg123
#   ├── services/
#   │   ├── alarm_service.py   ← Daily 7 AM alarm (thread)
#   │   └── voice_assistant.py ← "Hey Chat" → GPT Realtime → speak
#   ├── shared/
#   │   ├── realtime.py        ← OpenAI Realtime API WebSocket client
#   │   └── tts.py             ← OpenAI standard TTS (for alarm)
#   ├── assets/sounds/         ← Generated audio cached here
#   └── logs/pispace.log       ← Application log
# ============================================================
from __future__ import annotations

# ── Suppress ALSA / JACK stderr noise ──────────────────────────────────
# PyAudio (used by speech_recognition) probes every ALSA PCM device on
# import, printing hundreds of harmless "Unknown PCM" and "Cannot
# connect to JACK" lines to stderr.  We silence them at the C level
# BEFORE any audio library is imported.
import ctypes, os  # noqa: E401 — must run before audio imports

def _suppress_alsa_jack_noise() -> None:
    """Redirect libasound errors to a no-op handler & hide JACK warnings."""
    # ---- ALSA ----
    # snd_lib_error_set_handler() accepts a C callback; passing a no-op
    # makes libasound swallow every diagnostic it would normally dump.
    try:
        _ERROR_HANDLER = ctypes.CFUNCTYPE(
            None,
            ctypes.c_char_p,  # file
            ctypes.c_int,     # line
            ctypes.c_char_p,  # function
            ctypes.c_int,     # err
            ctypes.c_char_p,  # fmt
        )
        _noop = _ERROR_HANDLER(lambda *_: None)
        ctypes.cdll.LoadLibrary("libasound.so.2").snd_lib_error_set_handler(_noop)
        # Keep a reference so the callback isn't garbage-collected
        _suppress_alsa_jack_noise._ref = _noop  # type: ignore[attr-defined]
    except OSError:
        pass  # libasound not found — nothing to suppress

    # ---- JACK ----
    # JACK prints "Cannot connect to server" directly to fd 2 (stderr).
    # There's no C hook for this, so we temporarily redirect the raw
    # file descriptor to /dev/null while PyAudio probes devices, then
    # restore it so Python's own stderr still works.
    os.environ.setdefault("JACK_NO_START_SERVER", "1")

_suppress_alsa_jack_noise()

# ── Silence JACK stderr during all audio-related imports ────────────────
# JACK dumps "Cannot connect to server" every time PyAudio enumerates
# devices, which speech_recognition triggers on import.  We redirect
# fd 2 → /dev/null for this block, then restore it.
_real_stderr_fd = os.dup(2)
_devnull_fd = os.open(os.devnull, os.O_WRONLY)
os.dup2(_devnull_fd, 2)
os.close(_devnull_fd)

try:
    import threading  # to run the alarm in a background thread

    # Import the settings singleton (reads .env automatically)
    from config.settings import settings

    # Import the project logger
    from core.logger import get_logger

    # Import device controllers
    from devices.lights import LightsController
    from devices.microphone import Microphone

    # Import services
    from services.alarm_service import AlarmService
    from services.ledfx_controller import LedFxController
    from services.voice_assistant import VoiceAssistant

    # Import TTS for the startup announcement
    from shared.tts import speak_text
finally:
    # Restore real stderr so Python logging / tracebacks work normally
    os.dup2(_real_stderr_fd, 2)
    os.close(_real_stderr_fd)

# Create the main logger
logger = get_logger("main")


def main() -> None:
    """
    Entry point — initializes all systems and starts the app.

    Steps:
    1. Create the lights controller (connects to WLED).
    2. Create the microphone handler (for wake word).
    3. Speak a startup confirmation (OpenAI standard TTS).
    4. Start the alarm service in a background thread.
    5. Start the voice assistant on the main thread.

    Runs until killed (Ctrl+C or Pi shutdown).
    """

    # ── Step 1: Initialize the lights controller ────────────────────────
    # Creates a LightsController that knows the WLED URL from .env.
    logger.info(
        "Initializing lights (WLED URL: %s)...", settings.wled_url,
    )
    lights = LightsController(settings)
    ledfx = LedFxController(settings)
    lights.ledfx = ledfx  # coordinate: pause LedFx before direct WLED commands

    # ── Step 2: Initialize the microphone (wake word only) ──────────────
    # The wake word detector uses openWakeWord locally on-device.
    # The actual conversation uses OpenAI Realtime API directly.
    logger.info("Initializing microphone (wake word detection)...")
    microphone = Microphone(settings)
    morning_check_in_event = threading.Event()

    # ── Step 3: Speak startup confirmation ──────────────────────────────
    # Uses OpenAI's standard TTS API (cheap) to confirm we're online.
    logger.info("Speaking startup message...")
    try:
        speak_text(settings, settings.startup_text)
        logger.info("✅ Startup announcement complete.")
    except Exception as err:
        # Don't crash — alarm + voice assistant can still work
        logger.warning("Startup TTS failed: %s", err)

    # ── Step 4: Start the alarm in a background thread ──────────────────
    # The alarm sleeps until ALARM_TIME (07:00), triggers lights + sound,
    # then loops for the next day. Runs in a daemon thread so it stops
    # automatically when the main thread exits.
    logger.info("Starting alarm service (daily at %s)...", settings.alarm_time)

    alarm_service = AlarmService(
        settings,
        lights,
        on_morning_routine_requested=morning_check_in_event.set,
    )
    alarm_thread = threading.Thread(
        target=alarm_service.run,   # function to run in the thread
        name="alarm-thread",        # label for debugging
        daemon=True,                # auto-stop when main thread exits
    )
    alarm_thread.start()
    logger.info("✅ Alarm thread started.")

    # ── Step 5: Start the voice assistant on the main thread ────────────
    # Runs on main thread because:
    #   - Needs the mic for wake word detection.
    #   - Should respond to Ctrl+C for clean shutdown.
    #   - It's the primary interactive feature.
    logger.info(
        "Starting voice assistant (wake word: '%s')...",
        settings.wake_word,
    )
    voice_assistant = VoiceAssistant(
        settings,
        lights,
        microphone,
        ledfx=ledfx,
        morning_check_in_event=morning_check_in_event,
    )

    try:
        # This blocks forever — listening for "Hey Chat"
        voice_assistant.run()
    except KeyboardInterrupt:
        # Ctrl+C — exit cleanly
        logger.info("👋 Shutting down PiSpace. Goodbye!")


# ── Script Entry Point ──────────────────────────────────────────────────
# Runs only when you execute: python main.py
# Does NOT run when imported as a module.
if __name__ == "__main__":
    main()
