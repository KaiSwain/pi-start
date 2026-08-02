# ============================================================
# services/voice_assistant.py — "Hey Chat" Voice Assistant
# ============================================================
# Continuously listens for the wake word "Hey Chat". When heard:
#
#   1. 🔵 Lights turn BLUE  → connecting to GPT
#   2. 🎤 Opens a Realtime API WebSocket to GPT
#   3. 🎤 Streams your mic audio directly to GPT
#   4. 🤖 GPT hears you, thinks, and starts speaking
#   5. 🟢 Lights turn GREEN → GPT is answering
#   6. 🔊 GPT's voice plays through the speaker in real-time
#   7. 🔵 Lights turn BLUE  → listening for your next question
#   8. 🔁 Repeat steps 3-7 (multi-turn conversation)
#   9. 🛑 You say "chat stop" → GPT says goodbye
#  10. ⚫ Lights turn OFF   → back to wake-word standby
#
# The conversation stays open until you say "chat stop".
# This gives you a natural back-and-forth with GPT.
#
# The Realtime API replaces three separate services:
#   - No separate speech-to-text (GPT hears raw audio)
#   - No separate ChatGPT call (built into the realtime model)
#   - No separate text-to-speech (GPT speaks back directly)
#
# This runs on the MAIN THREAD, started from main.py.
#
# Usage:
#   assistant = VoiceAssistant(settings, lights, microphone)
#   assistant.run()   # blocks forever — main thread
# ============================================================
from __future__ import annotations

import asyncio  # to run the async Realtime API client
import re       # normalize spoken light commands
import time     # short settle delay before mic calibration
from pathlib import Path
from threading import Event

from config.settings import Settings           # configuration
from core.logger import get_logger             # project logger
from devices.lights import LightsController    # WLED light control
from devices.microphone import Microphone      # wake word detection
from services.ledfx_controller import LedFxController
from devices.speaker import play_mp3
from shared.realtime import run_conversation, DEFAULT_INSTRUCTIONS  # GPT voice
from shared.tts import speak_text

# Logger tagged "voice"
logger = get_logger("voice")

SESSION_EXIT_SOUND = Path(__file__).resolve().parent.parent / "assets" / "sounds" / "session_exit.mp3"

LIGHT_COLOR_COMMANDS = {
    "red": ("red", lambda lights: lights.set_red()),
    "green": ("green", lambda lights: lights.set_color(0, 255, 0)),
    "blue": ("blue", lambda lights: lights.set_blue()),
    "purple": ("purple", lambda lights: lights.set_color(128, 0, 255)),
    "pink": ("pink", lambda lights: lights.set_color(255, 105, 180)),
    "yellow": ("yellow", lambda lights: lights.set_color(255, 215, 0)),
    "orange": ("orange", lambda lights: lights.set_color(255, 120, 0)),
    "white": ("white", lambda lights: lights.set_color(255, 255, 255)),
    "warm white": ("warm white", lambda lights: lights.set_warm_white()),
}

LIGHT_BRIGHTNESS_COMMANDS = (
    (("dim the lights", "dim my lights", "lights dim", "make the lights dim", "lower the brightness", "turn the brightness down", "make them dim", "make it dim", "dimmer"), "dim", lambda lights: lights.dim(), "Okay, dimming the lights."),
    (("brighten the lights", "make the lights brighter", "turn the brightness up", "raise the brightness", "make them brighter", "make it brighter", "brighter"), "brighten", lambda lights: lights.brighten(), "Okay, brightening the lights."),
    (("set brightness low", "lights low", "low brightness"), "low", lambda lights: lights.set_brightness(60), "Okay, setting the lights low."),
    (("set brightness medium", "lights medium", "medium brightness"), "medium", lambda lights: lights.set_brightness(140), "Okay, setting the lights to medium brightness."),
    (("set brightness high", "lights high", "high brightness"), "high", lambda lights: lights.set_brightness(255), "Okay, setting the lights bright."),
)

NUMBER_WORDS = {
    "ten": 10,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
    "hundred": 100,
}

MORNING_VERSE_RULES = (
    " MORNING MODE RULES: After the user says what they need to do today, every substantive "
    "response must include exactly one short Bible verse from the World English Bible (WEB), "
    "plus the verse reference, plus one practical supportive suggestion. Keep it brief and warm. "
    "Do not skip the verse. If you are not confident in the exact WEB wording, say the reference "
    "and clearly label the wording as a paraphrase. If the user asks a follow-up question during "
    "this same morning session, still include one short WEB verse unless they are only saying goodbye."
)

POST_SESSION_WAKE_WORD_COOLDOWN_SECONDS = 2.5
LEDFX_ENABLE_PHRASES = (
    "start ledfx",
    "turn on ledfx",
    "enable ledfx",
    "use ledfx",
    "activate ledfx",
    "switch to ledfx",
    "start ledfx",
    "turn on ledfx",
    "use ledfx",
    "start led fx",
    "turn on led fx",
    "use led fx",
    "activate led fx",
    "switch to led fx",
    "start fx",
    "turn on fx",
    "use fx",
    "start music mode",
    "turn on music mode",
    "use music mode",
    "music lights on",
    "reactive lights on",
    "activate reactive lights",
)
LEDFX_DISABLE_PHRASES = (
    "stop ledfx",
    "turn off ledfx",
    "disable ledfx",
    "stop ledfx",
    "turn off ledfx",
    "disable ledfx",
    "stop led fx",
    "turn off led fx",
    "disable led fx",
    "stop fx",
    "turn off fx",
    "music lights off",
    "reactive lights off",
)
LEDFX_EFFECT_ALIASES = {
    "magnitude": "magnitude",
    "magintude": "magnitude",
    "magnatude": "magnitude",
    "magitude": "magnitude",
}
LEDFX_QUICK_EFFECT_COMMANDS = (
    {
        "phrases": (
            "lights magnitude",
            "light magnitude",
            "magnitude lights",
            "magnitude light",
            "lights magintude",
            "light magintude",
            "magintude lights",
            "magintude light",
        ),
        "effect": "magnitude",
        "config": {
            "mirror": True,
            "frequency_range": "Bass",
        },
        "ack": "Okay, setting LedFx to Magnitude with mirror on and Bass mode.",
    },
)


class VoiceAssistant:
    """
    Voice-activated assistant: "Hey Chat" → GPT → spoken answer.

    Parameters
    ----------
    settings : Settings
        Application settings (API key, wake word, voice, etc.).
    lights : LightsController
        WLED light controller for visual feedback.
    microphone : Microphone
        Local wake word detector (uses openWakeWord).
    """

    def __init__(
        self,
        settings: Settings,
        lights: LightsController,
        microphone: Microphone,
        ledfx: LedFxController | None = None,
        morning_check_in_event: Event | None = None,
    ) -> None:
        """
        Store references to all required components.

        Parameters
        ----------
        settings : Settings
            Application settings.
        lights : LightsController
            WLED light controller.
        microphone : Microphone
            Local wake word detector.
        """
        self.settings: Settings = settings
        self.lights: LightsController = lights
        self.microphone: Microphone = microphone
        self.ledfx: LedFxController | None = ledfx
        self.morning_check_in_event: Event | None = morning_check_in_event
        self.session_light_override_active: bool = False

    @staticmethod
    def _normalize_transcript(text: str) -> str:
        lowered = text.lower()
        alias_patterns = {
            r"\bled\s*fx\b": " ledfx ",
            r"\bled\s*effects?\b": " ledfx ",
            r"\bldfx\b": " ledfx ",
            r"\bmusic\s*fx\b": " ledfx ",
            r"\breactive\s*fx\b": " ledfx ",
        }
        for pattern, replacement in alias_patterns.items():
            lowered = re.sub(pattern, replacement, lowered)

        return " ".join(re.sub(r"[^a-z0-9]+", " ", lowered).split())

    @staticmethod
    def _extract_brightness_percent(normalized: str) -> int | None:
        percent_match = re.search(r"\b(\d{1,3})\s*percent\b", normalized)
        if percent_match:
            return max(1, min(100, int(percent_match.group(1))))

        symbol_match = re.search(r"\b(\d{1,3})\s*%", normalized)
        if symbol_match:
            return max(1, min(100, int(symbol_match.group(1))))

        word_match = re.search(
            r"\b(?:to|at|around)?\s*(ten|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred)\s+percent\b",
            normalized,
        )
        if word_match:
            return NUMBER_WORDS[word_match.group(1)]

        plain_number_match = re.search(
            r"\b(?:brightness\s*(?:to)?|lights\s*(?:to)?|dim\s+the\s+lights\s+to|make\s+the\s+lights\s+to)\s*(\d{1,3})\b",
            normalized,
        )
        if plain_number_match:
            return max(1, min(100, int(plain_number_match.group(1))))

        return None

    @staticmethod
    def _clean_command_target(text: str) -> str:
        cleaned = re.sub(r"^(?:the|a|an|my|our|called|named|to)\s+", "", text).strip()
        cleaned = re.sub(r"\b(?:please|for me|right now)$", "", cleaned).strip()
        return cleaned

    @classmethod
    def _extract_command_target(cls, normalized: str, markers: tuple[str, ...]) -> str | None:
        for marker in sorted(markers, key=len, reverse=True):
            if marker not in normalized:
                continue

            tail = normalized.split(marker, 1)[1].strip()
            if not tail:
                continue

            cleaned = cls._clean_command_target(tail)
            if cleaned:
                return cleaned

        return None

    def _handle_ledfx_command(self, normalized: str) -> str | None:
        if self.ledfx is None:
            return None

        for quick_command in LEDFX_QUICK_EFFECT_COMMANDS:
            if any(phrase in normalized for phrase in quick_command["phrases"]):
                effect_name = self.ledfx.set_effect(
                    quick_command["effect"],
                    config=quick_command["config"],
                )
                if effect_name is None:
                    return "I couldn't start that LedFx effect right now."

                self.session_light_override_active = True
                return quick_command["ack"]

        if normalized in {"fx", "ledfx"}:
            activated = self.ledfx.activate_default()
            if activated is None:
                return "I couldn't reach LedFx right now."

            self.session_light_override_active = True
            mode, name = activated
            if mode == "scene":
                return f"Okay, activating LedFx scene {name}."
            if mode == "effect":
                return f"Okay, starting LedFx effect {name}."
            return f"Okay, turning on LedFx for {name}."

        if any(phrase in normalized for phrase in LEDFX_ENABLE_PHRASES):
            activated = self.ledfx.activate_default()
            if activated is None:
                return "I couldn't reach LedFx right now."

            self.session_light_override_active = True
            mode, name = activated
            if mode == "scene":
                return f"Okay, activating LedFx scene {name}."
            if mode == "effect":
                return f"Okay, starting LedFx effect {name}."
            return f"Okay, turning on LedFx for {name}."

        if any(phrase in normalized for phrase in LEDFX_DISABLE_PHRASES):
            scene_name = self.ledfx.deactivate_scene()
            if scene_name:
                self.session_light_override_active = True
                return f"Okay, turning off LedFx scene {scene_name}."

            virtual_name = self.ledfx.deactivate_virtual()
            if virtual_name:
                self.session_light_override_active = True
                return f"Okay, turning off LedFx on {virtual_name}."

            return "I couldn't reach LedFx right now."

        scene_target = self._extract_command_target(
            normalized,
            ("ledfx scene", "activate scene", "start scene", "turn on scene", "use scene"),
        )
        if scene_target:
            scene_name = self.ledfx.activate_scene(scene_target)
            if scene_name is None:
                return f"I couldn't find a LedFx scene called {scene_target}."

            self.session_light_override_active = True
            return f"Okay, activating LedFx scene {scene_name}."

        effect_target = self._extract_command_target(
            normalized,
            ("ledfx effect", "music effect", "reactive effect", "use effect"),
        )
        if effect_target is None and any(keyword in normalized for keyword in ("ledfx", "music", "reactive", "fx")):
            effect_match = re.search(
                r"\b(?:start|use|set|activate|turn on)\s+(?:the\s+)?(.+?)\s+(?:effect|fx)\b",
                normalized,
            )
            if effect_match:
                effect_target = self._clean_command_target(effect_match.group(1))

        if effect_target in LEDFX_EFFECT_ALIASES:
            effect_target = LEDFX_EFFECT_ALIASES[effect_target]

        if effect_target:
            effect_name = self.ledfx.set_effect(effect_target)
            if effect_name is None:
                return f"I couldn't find a LedFx effect called {effect_target}."

            self.session_light_override_active = True
            return f"Okay, starting LedFx effect {effect_name}."

        return None

    def _handle_wled_effect_command(self, normalized: str, refers_to_lights: bool) -> str | None:
        preset_target = self._extract_command_target(
            normalized,
            ("wled preset", "lights preset", "light preset"),
        )
        if preset_target:
            if not self.lights.apply_preset(preset_target):
                return f"I couldn't find a WLED preset called {preset_target}."

            self.session_light_override_active = True
            return f"Okay, activating WLED preset {preset_target}."

        effect_target = self._extract_command_target(
            normalized,
            ("wled effect", "lights effect", "light effect"),
        )
        if effect_target is None and refers_to_lights:
            effect_match = re.search(
                r"\b(?:start|use|set|turn on|activate)\s+(?:the\s+)?(.+?)\s+(?:effect|fx)\b",
                normalized,
            )
            if effect_match:
                effect_target = self._clean_command_target(effect_match.group(1))

        if effect_target:
            effect = self.lights.resolve_effect(effect_target)
            if effect is None:
                return f"I couldn't find a WLED effect called {effect_target}."

            self.session_light_override_active = True
            self.lights.set_effect(effect_target)
            return f"Okay, setting the WLED effect to {effect[1]}."

        return None

    def _set_session_listening_lights(self, mode: str = "normal") -> None:
        if self.session_light_override_active:
            logger.info("Skipping listening status lights because a user light command is active.")
            return

        if mode == "morning":
            logger.info("🎤 Morning check-in listening — lights stay red.")
            self.lights.set_red()
            return

        logger.info("🎤 Listening — lights → blue.")
        self.lights.set_blue()

    def _set_session_responding_lights(self, mode: str = "normal") -> None:
        if self.session_light_override_active:
            logger.info("Skipping responding status lights because a user light command is active.")
            return

        if mode == "morning":
            logger.info("🌅 Morning response — lights stay red.")
            self.lights.set_red()
            return

        if self.ledfx is not None:
            logger.info("🎵 GPT responding — LedFx Magnitude.")
            self.ledfx.set_effect(
                "magnitude",
                config={"mirror": True, "frequency_range": "Bass"},
            )
        else:
            logger.info("💚 GPT responding — lights → green.")
            self.lights.set_green()

    def _apply_spoken_light_command(self, transcript: str) -> str | None:
        normalized = self._normalize_transcript(transcript)

        if not normalized:
            return None

        refers_to_lights = any(
            token in normalized
            for token in ("light", "lights", "lamp", "lamps", "room", "led", "color", "colour")
        )

        ledfx_ack = self._handle_ledfx_command(normalized)
        if ledfx_ack is not None:
            logger.info("🎵 Spoken LedFx command detected: %s", normalized)
            return ledfx_ack

        wled_effect_ack = self._handle_wled_effect_command(normalized, refers_to_lights)
        if wled_effect_ack is not None:
            logger.info("🌈 Spoken WLED effect command detected: %s", normalized)
            return wled_effect_ack

        if any(phrase in normalized for phrase in (
            "turn off the lights",
            "turn off my lights",
            "turn the lights off",
            "lights off",
            "shut off the lights",
            "switch off the lights",
            "turn off my light",
        )):
            logger.info("💡 Spoken light command detected: off")
            self.session_light_override_active = True
            self.lights.turn_off()
            return "Okay, turning off the lights."

        if refers_to_lights and any(phrase in normalized for phrase in (
            "turn on the lights",
            "turn on my lights",
            "lights on",
            "switch on the lights",
        )):
            logger.info("💡 Spoken light command detected: warm white")
            self.session_light_override_active = True
            self.lights.set_warm_white()
            return "Okay, turning on the lights."

        if "warm white" in normalized or (refers_to_lights and "warmer" in normalized):
            logger.info("💡 Spoken light command detected: warm white")
            self.session_light_override_active = True
            self.lights.set_warm_white()
            return "Okay, setting the lights to warm white."

        brightness_percent = self._extract_brightness_percent(normalized)
        if brightness_percent is not None and (
            refers_to_lights
            or "brightness" in normalized
            or "dim" in normalized
            or "bright" in normalized
        ):
            logger.info("💡 Spoken light command detected: brightness %s%%", brightness_percent)
            self.session_light_override_active = True
            self.lights.set_brightness_percent(brightness_percent)
            return f"Okay, setting the lights to {brightness_percent} percent."

        for phrases, label, action, acknowledgement in LIGHT_BRIGHTNESS_COMMANDS:
            if any(phrase in normalized for phrase in phrases):
                logger.info("💡 Spoken light command detected: %s", label)
                self.session_light_override_active = True
                action(self.lights)
                return acknowledgement

        for trigger, (label, action) in LIGHT_COLOR_COMMANDS.items():
            if trigger == "warm white":
                continue

            if trigger in normalized and (
                refers_to_lights
                or any(word in normalized for word in ("make", "set", "change", "turn"))
            ):
                logger.info("💡 Spoken light command detected: %s", label)
                self.session_light_override_active = True
                action(self.lights)
                return f"Okay, setting the lights to {label}."

        return None

    def _run_realtime_session(
        self,
        *,
        instructions: str,
        stop_phrase: str,
        on_listening=None,
        on_responding=None,
    ) -> None:
        """Run a single Realtime voice session with custom instructions."""
        logger.info("🔌 Connecting to OpenAI Realtime API...")
        session_instructions = (
            instructions
            + " Your name is Jarvis. If the user asks your name, say Jarvis."
            + f" The user can end the conversation by saying '{stop_phrase}'."
        )

        listening_callback = on_listening or (
            lambda: (
                self._set_session_listening_lights(),
            )
        )
        responding_callback = on_responding or (
            lambda: (
                self._set_session_responding_lights(),
            )
        )

        asyncio.run(
            run_conversation(
                api_key=self.settings.openai_api_key,
                model=self.settings.openai_realtime_model,
                voice=self.settings.openai_realtime_voice,
                instructions=session_instructions,
                vad_threshold=self.settings.realtime_vad_threshold,
                mic_log_every_chunks=self.settings.realtime_mic_log_every_chunks,
                stop_phrase=stop_phrase,
                mic_device_index=self.microphone.mic_device_index,
                speaker_device_index=self.settings.speaker_device_index,
                on_listening=listening_callback,
                on_responding=responding_callback,
                on_done=lambda: logger.info("✅ Session ended."),
                on_error=lambda err: logger.error(
                    "Realtime API error: %s",
                    err.get("message", err) if isinstance(err, dict) else err,
                ),
                on_user_transcript=self._apply_spoken_light_command,
                on_local_command_ack=lambda text: speak_text(self.settings, text),
                on_assistant_text=lambda text: speak_text(self.settings, text),
            )
        )

    def _play_exit_sound(self) -> None:
        """Play the session exit sound effect."""
        try:
            play_mp3(SESSION_EXIT_SOUND, self.settings)
        except Exception as err:
            logger.warning("Failed to play exit sound: %s", err)

    def _handle_command(self) -> None:
        """
        Handle a multi-turn voice conversation after wake word.

        Full flow:
        1. Lights → BLUE (user knows we're connecting)
        2. Open Realtime WebSocket to GPT
        3. Stream mic → GPT (user speaks their question)
        4. GPT's Server VAD detects end of speech
        5. Lights → GREEN (GPT is generating + speaking answer)
        6. GPT's audio response plays through the speaker
        7. Lights → BLUE (listening for your next question)
        8. Repeat steps 3-7 (multi-turn conversation)
        9. User says "chat stop" → GPT says goodbye
        10. Lights → OFF (back to wake-word standby)

        This method blocks for the ENTIRE conversation (multiple
        turns) until you say "chat stop", then returns to the
        wake word listening loop.
        """
        # ── Lights → BLUE (connecting/listening) ───────────────────────
        logger.info("💙 Wake word detected! Lights → blue.")
        try:
            self.lights.set_blue()
        except Exception as err:
            logger.warning("Failed to set lights to blue: %s", err)

        # ── Check API key ──────────────────────────────────────────────
        if not self.settings.openai_api_key:
            logger.error(
                "❌ OPENAI_API_KEY not set. Cannot use voice assistant."
            )
            try:
                self.lights.turn_off()
            except Exception:
                pass
            return

        # ── Run the Realtime API conversation ──────────────────────────
        # asyncio.run() starts an event loop, runs the async conversation,
        # and blocks until it's done. Perfect for our sequential flow.
        try:
            self.session_light_override_active = False
            self._run_realtime_session(
                instructions=(
                    DEFAULT_INSTRUCTIONS
                    + " The system can control room lights locally. When the user asks to turn the lights on, off, or change their color, "
                    + "assume they mean the room lights, even if they just say 'them' or only name a color. Briefly acknowledge the completed "
                    + "change conversationally and do not ask follow-up questions like 'where' or 'which lights' unless they mention multiple zones. "
                    + "The user can also ask to dim, brighten, or set exact brightness percentages like 20 percent, which should be treated as room-light brightness commands."
                    + " If the user explicitly mentions LedFx, scenes, or music-reactive effects, treat that as a request for the LedFx system rather than plain static room-light color control."
                ),
                stop_phrase=self.settings.conversation_stop_phrase,
            )
            self.microphone.suppress_for(POST_SESSION_WAKE_WORD_COOLDOWN_SECONDS)
            self._play_exit_sound()
            if self.session_light_override_active:
                logger.info("Keeping user lights after session exit.")
            else:
                self.lights.flash_yellow_once()
        except Exception as err:
            logger.error("Voice conversation failed: %s", err)
            try:
                self.lights.turn_off()
            except Exception:
                pass

    def _handle_morning_check_in(self) -> None:
        """Run the special post-alarm supportive morning session."""
        logger.info("🌅 Starting supportive morning check-in.")

        self.microphone.release()

        try:
            self.lights.set_red()
        except Exception as err:
            logger.warning("Failed to set lights red for morning routine: %s", err)

        try:
            speak_text(self.settings, self.settings.morning_prompt_text)
        except Exception as err:
            logger.warning("Morning prompt TTS failed: %s", err)

        try:
            self.session_light_override_active = False
            self._run_realtime_session(
                instructions=(
                    self.settings.morning_check_in_instructions
                    + MORNING_VERSE_RULES
                    + " The system can also control room lights locally if the user asks. Assume color requests refer to the room lights, even if "
                    + "the user only says 'them' or names a color. Briefly acknowledge those light changes as completed and do not ask where unless "
                    + "they explicitly mention multiple light zones. Brightness requests like dim, brighter, or lower the lights should also be "
                    + "treated as room-light commands, including exact percentages like 15 percent or 40 percent."
                    + " If the user explicitly asks for LedFx, a scene, or a music-reactive effect, treat that as a LedFx control request."
                ),
                stop_phrase=self.settings.conversation_stop_phrase,
                on_listening=lambda: (
                    self._set_session_listening_lights("morning"),
                ),
                on_responding=lambda: (
                    self._set_session_responding_lights("morning"),
                ),
            )
        except Exception as err:
            logger.error("Morning check-in failed: %s", err)
        finally:
            try:
                self.microphone.suppress_for(POST_SESSION_WAKE_WORD_COOLDOWN_SECONDS)
                self._play_exit_sound()
                if self.session_light_override_active:
                    logger.info("Keeping user lights after morning session exit.")
                else:
                    self.lights.set_warm_white()
            except Exception as light_err:
                logger.warning("Failed to restore lights after morning routine: %s", light_err)

    def run(self) -> None:
        """
        Main voice assistant loop — runs forever on the main thread.

        1. Calibrate mic for ambient noise.
        2. Loop forever:
           a. Listen for a short phrase.
           b. Check if the wake word was in it.
           c. If yes → run _handle_command().
           d. If no → loop back and keep listening.

        This method never returns (runs until Ctrl+C / shutdown).
        """
        # Check if the microphone system is available
        if not self.microphone.is_available:
            logger.error(
                "❌ Voice assistant cannot start — microphone not available. "
                "Install: pip install openwakeword PyAudio"
            )
            return

        logger.info(
            "🎙️ Voice assistant started. Say '%s' to activate!",
            self.settings.wake_word,
        )

        # Give the room a brief moment to go quiet after the startup
        # announcement so the mic calibration does not measure speaker
        # echo instead of the real ambient noise floor.
        if self.settings.wake_word_calibration_delay > 0:
            logger.info(
                "Waiting %.1fs before mic calibration so startup audio can settle...",
                self.settings.wake_word_calibration_delay,
            )
            time.sleep(self.settings.wake_word_calibration_delay)

        # Calibrate the mic against background noise (~1 second).
        self.microphone.calibrate(duration=1.0)

        # Main listening loop — runs forever
        while True:
            try:
                if self.morning_check_in_event and self.morning_check_in_event.is_set():
                    self.morning_check_in_event.clear()
                    self._handle_morning_check_in()
                    continue

                # Listen for a short phrase and check for wake word.
                # This blocks until audio is detected.
                if self.microphone.listen_for_wake_word():
                    # Wake word detected! Run the full conversation.
                    self._handle_command()

            except KeyboardInterrupt:
                # Ctrl+C — exit gracefully
                logger.info("Voice assistant stopped by user.")
                return

            except Exception as err:
                # Unexpected error — log and keep going.
                # The assistant should survive transient failures.
                logger.error("Voice assistant error: %s", err)
