# ============================================================
# config/settings.py — Central Configuration
# ============================================================
# Every setting used anywhere in the project lives here.
#
# How it works:
#   1. python-dotenv reads the .env file at the project root
#      and puts each line into os.environ.
#   2. The Settings dataclass pulls values out of os.environ
#      with sensible defaults so the app can start even when
#      some variables are missing.
#   3. Other modules import the singleton:
#        from config.settings import settings
# ============================================================
from __future__ import annotations

import os                        # for reading environment variables
from dataclasses import dataclass, field  # immutable config container
from pathlib import Path          # cross-platform file paths

# python-dotenv reads the .env file and loads variables into os.environ.
from dotenv import load_dotenv
load_dotenv()


# ── Directory Paths ─────────────────────────────────────────────────────
# All paths are relative to this file's parent's parent (the project root).
# config/settings.py → config/ → start/  (so parent.parent = start/)
BASE_DIR: Path   = Path(__file__).resolve().parent.parent   # start/
DATA_DIR: Path   = BASE_DIR / "data"                        # start/data/
LOGS_DIR: Path   = BASE_DIR / "logs"                        # start/logs/
ASSETS_DIR: Path = BASE_DIR / "assets"                      # start/assets/


def _optional_env(name: str) -> str | None:
    value = os.environ.get(name)
    if value is None:
        return None

    stripped = value.strip()
    return stripped or None


def _parse_named_int_map(raw: str | None) -> dict[str, int]:
    aliases: dict[str, int] = {}
    if not raw:
        return aliases

    for entry in raw.split(","):
        name, separator, value = entry.partition(":")
        if not separator:
            continue

        normalized_name = " ".join(name.lower().split())
        try:
            aliases[normalized_name] = int(value.strip())
        except ValueError:
            continue

    return aliases


@dataclass(frozen=True)
class Settings:
    """
    Immutable container for every configuration value.

    frozen=True means once created, no attribute can be changed —
    this prevents accidental mutation of settings at runtime.
    """

    # ── Daily Alarm ─────────────────────────────────────────────────────
    # alarm_time: When the alarm fires each day (24-hour "HH:MM" format).
    alarm_time: str = os.environ.get("ALARM_TIME", "07:00")

    # alarm_text: The sentence spoken out loud when the alarm fires.
    alarm_text: str = os.environ.get(
        "ALARM_TEXT",
        "Good morning. It's 7 AM. Time to start the day.",
    )

    # alarm_repeat_count: How many times the alarm sound replays.
    alarm_repeat_count: int = int(os.environ.get("ALARM_REPEAT_COUNT", "3"))

    # alarm_repeat_pause: Seconds of silence between each repeat.
    alarm_repeat_pause: float = float(os.environ.get("ALARM_REPEAT_PAUSE", "1.0"))

    # alarm_audio_file: Optional local .mp3 to use instead of TTS.
    # If set, the file is played directly; OpenAI TTS is not called.
    alarm_audio_file: str | None = os.environ.get("ALARM_AUDIO_FILE")

    # morning_routine_enabled: Whether the alarm should trigger a
    # follow-up supportive check-in session after the wake-up speech.
    morning_routine_enabled: bool = os.environ.get(
        "MORNING_ROUTINE_ENABLED", "true",
    ).strip().lower() in {"1", "true", "yes", "on"}

    # morning_alarm_text: The more assertive wake-up line spoken at
    # alarm time before the supportive check-in begins.
    morning_alarm_text: str = os.environ.get(
        "MORNING_ALARM_TEXT",
        "WAKE UP! Good morning! Get out of bed, you can do this day. "
        "In a moment I am going to ask what you need to do today.",
    )

    # morning_prompt_text: Spoken immediately before the morning
    # check-in session opens the mic for your answer.
    morning_prompt_text: str = os.environ.get(
        "MORNING_PROMPT_TEXT",
        "Good morning. Tell me what you have to do today, and I will give "
        "you a supportive World English Bible verse for the day. Say goodbye when you are done.",
    )

    # morning_check_in_instructions: Guidance for the special alarm-time
    # Realtime session that should feel supportive and encouraging.
    morning_check_in_instructions: str = os.environ.get(
        "MORNING_CHECKIN_INSTRUCTIONS",
        "You are a deeply supportive morning voice assistant on a Raspberry Pi. "
        "The user has just woken up. Start by warmly asking what they need to do today. "
        "After they answer, every substantive response in this morning session must include encouragement, "
        "exactly one short Bible verse from the World English Bible that fits their day, the verse reference, "
        "and one practical supportive suggestion. Keep it concise, gentle, and energizing. If you are not "
        "confident in the exact wording, give the reference and a short paraphrase instead of inventing a quote. "
        "Do not skip the verse unless the user is only saying goodbye. If the user says goodbye, give a brief warm sendoff and stop.",
    )

    # ── WLED Smart Lights ───────────────────────────────────────────────
    # wled_url: The HTTP endpoint of the WLED controller's JSON API.
    # All light commands (color, brightness, effects) are POST-ed here.
    wled_url: str = os.environ.get("WLED_URL", "http://wled.local/json/state")

    # wled_preset_aliases: Optional friendly names for preset IDs.
    # Example: relax:1,party:2,movie night:7
    wled_preset_aliases: dict[str, int] = field(
        default_factory=lambda: _parse_named_int_map(
            os.environ.get("WLED_PRESET_ALIASES"),
        ),
    )

    # ledfx_url: Local LedFx API root used for audio-reactive scenes/effects.
    ledfx_url: str = os.environ.get("LEDFX_URL", "http://127.0.0.1:8888").rstrip("/")

    # ledfx_virtual_id: Optional preferred LedFx virtual/device target.
    ledfx_virtual_id: str | None = _optional_env("LEDFX_VIRTUAL_ID")

    # ledfx_default_scene: Optional scene to activate for generic "start LedFx".
    ledfx_default_scene: str | None = _optional_env("LEDFX_DEFAULT_SCENE")

    # ledfx_default_effect: Optional effect to activate for generic "start LedFx".
    ledfx_default_effect: str | None = _optional_env("LEDFX_DEFAULT_EFFECT")

    # ── OpenAI API (one key for everything) ─────────────────────────────
    # openai_api_key: Your secret key from platform.openai.com.
    # Powers: alarm TTS, voice assistant, ChatGPT, realtime voice.
    openai_api_key: str | None = os.environ.get("OPENAI_API_KEY")

    # ── Standard TTS (for alarm + startup — cheap) ─────────────────────
    # openai_tts_voice: Voice used by the standard TTS API.
    # Options: alloy, ash, ballad, coral, echo, fable, nova, onyx, sage, shimmer.
    openai_tts_voice: str = os.environ.get("OPENAI_TTS_VOICE", "onyx")

    # ── Realtime Voice API (for the "Hey Chat" assistant) ───────────────
    # openai_realtime_model: The realtime model to connect to.
    openai_realtime_model: str = os.environ.get(
        "OPENAI_REALTIME_MODEL", "gpt-realtime",
    )

    # openai_realtime_voice: The voice GPT speaks with in realtime.
    # Options: alloy, ash, ballad, coral, echo, sage, shimmer, verse, marin, cedar.
    # "ash" has a deep, composed male tone suited for a Jarvis-style assistant.
    openai_realtime_voice: str = os.environ.get("OPENAI_REALTIME_VOICE", "ash")

    # ── Wake Word ───────────────────────────────────────────────────────
    # wake_word: Human-readable phrase shown in logs / startup speech.
    # strip() protects against accidental leading/trailing spaces in .env.
    wake_word: str = os.environ.get("WAKE_WORD", "hey chat").strip()

    # openwakeword_model: Built-in local wake-word model to use.
    # Supported examples: alexa, hey_jarvis, hey_mycroft, timer, weather.
    openwakeword_model: str = os.environ.get(
        "OPENWAKEWORD_MODEL", "hey_jarvis",
    ).strip().lower().replace(" ", "_")

    # openwakeword_threshold: Score required to trigger the wake word.
    # Lower = easier to trigger, but more likely to false-activate.
    openwakeword_threshold: float = float(
        os.environ.get("OPENWAKEWORD_THRESHOLD", "0.5"),
    )

    # openwakeword_vad_threshold: Optional local voice-activity filter.
    # Frames below this speech score are ignored by the wake-word model.
    openwakeword_vad_threshold: float = float(
        os.environ.get("OPENWAKEWORD_VAD_THRESHOLD", "0.25"),
    )

    # openwakeword_debounce_time: How long to suppress repeated triggers
    # after one activation, so a single phrase only fires once.
    openwakeword_debounce_time: float = float(
        os.environ.get("OPENWAKEWORD_DEBOUNCE_TIME", "1.0"),
    )

    # openwakeword_log_every_frames: How often to log the wake-word score
    # while idle. Each frame is 80 ms, so 25 ≈ every 2 seconds.
    openwakeword_log_every_frames: int = int(
        os.environ.get("OPENWAKEWORD_LOG_EVERY_FRAMES", "25"),
    )

    # openwakeword_noise_suppression: Whether to enable the lightweight
    # built-in Speex noise suppression before wake-word inference.
    openwakeword_noise_suppression: bool = os.environ.get(
        "OPENWAKEWORD_NOISE_SUPPRESSION", "false",
    ).strip().lower() in {"1", "true", "yes", "on"}

    # openwakeword_inference_framework: Backend used by openWakeWord.
    # "onnx" works well on the Pi with the package we installed.
    openwakeword_inference_framework: str = os.environ.get(
        "OPENWAKEWORD_INFERENCE_FRAMEWORK", "onnx",
    ).strip().lower()

    # realtime_vad_threshold: Server VAD sensitivity used once the
    # OpenAI Realtime session is open. Lower = easier to trigger when
    # you start speaking after the wake word.
    realtime_vad_threshold: float = float(
        os.environ.get("REALTIME_VAD_THRESHOLD", "0.25"),
    )

    # realtime_mic_log_every_chunks: How often to print raw mic levels
    # while streaming audio to OpenAI Realtime. 100ms per chunk means
    # 10 chunks ≈ once per second.
    realtime_mic_log_every_chunks: int = int(
        os.environ.get("REALTIME_MIC_LOG_EVERY_CHUNKS", "10"),
    )

    # conversation_stop_phrase: Spoken command that ends the live
    # Realtime session and returns PiSpace to wake-word standby.
    conversation_stop_phrase: str = os.environ.get(
        "CONVERSATION_STOP_PHRASE", "bye jarvis",
    ).strip()

    # wake_word_calibration_delay: Seconds to wait before the local
    # wake-word listener starts reading mic frames. This gives the room
    # a moment to settle after startup speech.
    wake_word_calibration_delay: float = float(
        os.environ.get("WAKE_WORD_CALIBRATION_DELAY", "1.5"),
    )

    # mic_device_index: Which microphone to use (index into PyAudio's
    # device list).  None = the system default microphone.
    mic_device_index: int | None = (
        int(os.environ.get("MIC_DEVICE_INDEX"))
        if os.environ.get("MIC_DEVICE_INDEX")
        else None
    )

    # mic_device_name: Preferred microphone name substring.
    # If set, PiSpace will search input devices for a matching name
    # and prefer that over a fragile numeric index.
    mic_device_name: str | None = _optional_env("MIC_DEVICE_NAME")

    # speaker_device_index: Which speaker/output to use (index into
    # PyAudio's device list).  None = the system default output.
    speaker_device_index: int | None = (
        int(os.environ.get("SPEAKER_DEVICE_INDEX"))
        if os.environ.get("SPEAKER_DEVICE_INDEX")
        else None
    )

    # ── Derived Paths (not from env vars) ───────────────────────────────
    # alarm_output_path: Where the generated alarm .mp3 is cached.
    alarm_output_path: Path = ASSETS_DIR / "sounds" / "alarm.mp3"

    # response_output_path: Where assistant response audio is saved.
    response_output_path: Path = ASSETS_DIR / "sounds" / "response.mp3"

    # startup_text: Confirmation sentence spoken when the system boots.
    startup_text: str = os.environ.get(
        "STARTUP_TEXT",
        "Pi assistant is online. Alarm is set. Listening for hey chat.",
    )


# ── Module-Level Singleton ──────────────────────────────────────────────
# Created once when the module is first imported.
# Usage:  from config.settings import settings
settings: Settings = Settings()
