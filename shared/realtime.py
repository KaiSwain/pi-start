# ============================================================
# shared/realtime.py — OpenAI Realtime Voice API Client
# ============================================================
# Handles a MULTI-TURN voice conversation with GPT via the
# OpenAI Realtime API over WebSocket.
#
# The conversation stays open until the user says the stop
# phrase (default: "chat stop"). This gives you a natural
# back-and-forth: you talk → GPT answers → you talk again →
# GPT answers again → … → you say "chat stop" → session ends.
#
# This replaces THREE separate services with ONE connection:
#   ❌ speech_recognition (STT)  — GPT hears you directly
#   ❌ ChatGPT REST API          — GPT thinks in realtime
#   ❌ ElevenLabs (TTS)          — GPT speaks back directly
#
# How it works:
#   1. Opens a WebSocket to wss://api.openai.com/v1/realtime
#   2. Configures the session (voice, VAD, audio format,
#      input transcription so we can detect "chat stop")
#   3. Streams raw mic audio to GPT continuously
#   4. GPT's Server VAD detects when you start/stop talking
#   5. GPT generates an audio response and streams it back
#   6. We play the audio chunks through the speaker
#   7. After GPT finishes, we go back to listening (lights blue)
#   8. Repeat until user says "chat stop"
#
# Audio format: 24kHz, 16-bit signed PCM, mono.
# All audio sent/received over the WebSocket is base64-encoded.
#
# Usage (called from voice_assistant.py):
#   asyncio.run(run_conversation(...))
# ============================================================
from __future__ import annotations

import asyncio     # async event loop for WebSocket + audio streaming
import audioop     # lightweight PCM resampling for device/API mismatch
import base64      # encode mic audio / decode response audio
import difflib     # fuzzy matching for imperfect stop-phrase transcripts
import io          # build in-memory WAV data for fallback STT
import json        # serialize/deserialize WebSocket messages
import os          # temporary stderr redirection for JACK noise
import re          # normalize stop-phrase transcripts before matching
import wave        # wrap raw PCM in WAV headers for transcription
from contextlib import contextmanager  # clean stderr suppression helper

import pyaudio     # raw microphone input and speaker output
import requests    # REST fallback transcription with OpenAI
import websockets  # WebSocket client for the Realtime API

try:
    import speech_recognition as sr  # local fallback stop-phrase STT
except ImportError:
    sr = None  # type: ignore[assignment]

from core.logger import get_logger  # project logger

# Logger tagged "realtime"
logger = get_logger("realtime")


@contextmanager
def _suppress_stderr():
    """
    Temporarily redirect fd 2 → /dev/null.

    PortAudio / JACK can print warnings directly to the raw stderr file
    descriptor while probing or opening devices.  We mute that noise
    around device-capability checks and stream setup so only useful app
    logs remain visible.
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

# ── Audio Constants ─────────────────────────────────────────────────────
# The Realtime API requires 24kHz, 16-bit PCM mono audio.
# These constants configure both the mic input and speaker output.

SAMPLE_RATE: int = 24_000       # 24,000 samples per second
CHANNELS: int = 1               # mono audio (single channel)
SAMPLE_WIDTH: int = 2           # 2 bytes per sample (16-bit)
PYAUDIO_FORMAT: int = pyaudio.paInt16  # 16-bit signed integers

# How much audio to send per WebSocket message.
# 100ms chunks = good balance of latency vs overhead.
CHUNK_DURATION_MS: int = 100
CHUNK_SAMPLES: int = int(SAMPLE_RATE * CHUNK_DURATION_MS / 1000)  # 2400 samples
CHUNK_BYTES: int = CHUNK_SAMPLES * SAMPLE_WIDTH                   # 4800 bytes

# The WebSocket URL template for the Realtime API.
REALTIME_URL: str = "wss://api.openai.com/v1/realtime?model={model}"

# Candidate hardware rates to try when a device cannot do 24kHz natively.
# OpenAI still receives / returns 24kHz audio — we resample at the edge.
DEVICE_RATE_CANDIDATES: tuple[int, ...] = (24_000, 48_000, 44_100, 32_000, 16_000, 8_000)

# System prompt that tells GPT how to behave as a voice assistant.
# Includes instructions about the "chat stop" command so GPT can
# say goodbye naturally before we close the connection.
DEFAULT_INSTRUCTIONS: str = (
    "You are Jarvis, a helpful voice assistant running on a Raspberry Pi. "
    "Keep your answers concise and conversational — they will be "
    "spoken out loud through a speaker. Avoid markdown formatting, "
    "bullet points, or code blocks. Respond naturally as if talking "
    "to someone in the room. If the user asks to turn lights on or off, "
    "or to change color, they mean the room WLED lights by default. Treat "
    "phrases like 'make them red' or 'change it to blue' as room-light "
    "commands. Briefly acknowledge the action as completed and do not ask "
    "which lights or where unless the user explicitly describes multiple "
    "different light zones."
)


def _normalize_phrase(text: str) -> str:
    """
    Normalize a transcript or command phrase for tolerant matching.

    We lowercase, replace punctuation with spaces, collapse repeated
    whitespace, and keep only letters / digits / spaces. This makes
    matching resilient to variations like "good-bye" vs "goodbye".
    """
    cleaned = re.sub(r"[^a-z0-9]+", " ", text.lower())
    return " ".join(cleaned.split())


def _stop_phrase_aliases(stop_phrase: str) -> set[str]:
    """
    Return normalized aliases that should count as the stop phrase.

    For "goodbye" we intentionally accept several shorter or imperfect
    recognition variants because short exit words are frequently clipped
    by speech recognition on the Pi.
    """
    normalized_stop_phrase = _normalize_phrase(stop_phrase)
    aliases = {normalized_stop_phrase}

    if normalized_stop_phrase == "goodbye":
        aliases.update(
            {
                "bye",
                "bye bye",
                "good bye",
                "good by",
                "good buy",
                "goodby",
                "goodbi",
                "good bay",
                "good pie",
            }
        )

    if normalized_stop_phrase == "bye jarvis":
        aliases.update(
            {
                "bye",
                "bye bye",
                "by jarvis",
                "buy jarvis",
                "bye harvest",
                "bye travis",
                "bye service",
                "goodbye jarvis",
                "good bye jarvis",
            }
        )

    return aliases


def _contains_stop_phrase(transcript: str, stop_phrase: str) -> bool:
    """
    Return True when the transcript contains the configured stop phrase.

    In addition to direct normalized substring matching, we also compare
    whitespace-stripped forms so "good bye" can match a configured
    phrase like "goodbye".
    """
    normalized_transcript = _normalize_phrase(transcript)
    transcript_compact = normalized_transcript.replace(" ", "")
    transcript_tokens = normalized_transcript.split()
    alias_set = _stop_phrase_aliases(stop_phrase)
    alias_compact_set = {alias.replace(" ", "") for alias in alias_set}

    if not normalized_transcript or not alias_set:
        return False

    for alias in alias_set:
        if alias and alias in normalized_transcript:
            return True

    for alias_compact in alias_compact_set:
        if alias_compact and alias_compact in transcript_compact:
            return True

    if "goodbye" in alias_compact_set or "byejarvis" in alias_compact_set:
        if transcript_compact in {"bye", "byebye", "goodby", "goodbi", "goodbuy", "goodbay", "goodpie"}:
            return True

        if transcript_compact.startswith("good") and 4 <= len(transcript_compact) <= len("goodbye"):
            return True

        if transcript_compact.endswith("bye") or transcript_compact.endswith("by"):
            return True

    # For the common spoken stop phrase "bye jarvis", require either an
    # explicit alias match above or at least one clear farewell token before
    # permitting fuzzy matching. This prevents phrases like "play jarvis"
    # from being treated as an exit command.
    if "byejarvis" in alias_compact_set:
        farewell_tokens = {
            "bye",
            "byebye",
            "goodbye",
            "goodby",
            "goodbi",
            "goodbuy",
            "goodbay",
            "good",
        }
        if not any(token in farewell_tokens for token in transcript_tokens):
            return False

    return any(
        difflib.SequenceMatcher(None, transcript_compact, alias_compact).ratio() >= 0.7
        for alias_compact in alias_compact_set
        if alias_compact
    )


def _pcm_to_wav_bytes(audio_bytes: bytes) -> bytes:
    """
    Wrap raw PCM bytes in a minimal WAV container.

    The fallback transcription endpoint expects a normal audio file,
    not bare PCM bytes, so we package the current user turn as mono
    24kHz 16-bit WAV in memory.
    """
    wav_buffer = io.BytesIO()
    with wave.open(wav_buffer, "wb") as wav_file:
        wav_file.setnchannels(CHANNELS)
        wav_file.setsampwidth(SAMPLE_WIDTH)
        wav_file.setframerate(SAMPLE_RATE)
        wav_file.writeframes(audio_bytes)
    return wav_buffer.getvalue()


def _fallback_transcribe(audio_bytes: bytes, api_key: str) -> str:
    """
    Transcribe a spoken turn as a fallback when Realtime text events are missing.

    The Realtime API should normally emit
    `conversation.item.input_audio_transcription.completed` for user speech,
    but if those events are absent we still want the local app to recognize
    the explicit stop phrase. This helper only exists for
    that narrow control-path fallback.
    """
    if not audio_bytes:
        return ""

    if api_key:
        try:
            wav_bytes = _pcm_to_wav_bytes(audio_bytes)
            response = requests.post(
                "https://api.openai.com/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {api_key}"},
                # The REST transcription endpoint currently accepts
                # whisper-1 here; the Realtime session itself still uses
                # gpt-4o-mini-transcription separately.
                data={"model": "whisper-1"},
                files={"file": ("turn.wav", wav_bytes, "audio/wav")},
                timeout=20,
            )
            response.raise_for_status()
            transcript = response.json().get("text", "").strip()
            if transcript:
                return transcript
        except Exception as err:
            logger.warning("OpenAI fallback transcription failed: %s", err)

    if sr is None:
        return ""

    recognizer = sr.Recognizer()
    audio_data = sr.AudioData(audio_bytes, SAMPLE_RATE, SAMPLE_WIDTH)

    try:
        return recognizer.recognize_google(audio_data).strip()
    except Exception as err:
        logger.warning("SpeechRecognition fallback failed: %s", err)
        return ""


def _extract_response_text(response: dict) -> str:
    """Best-effort extraction of assistant text from a response.done payload."""
    output_items = response.get("output") or []
    text_parts: list[str] = []

    for item in output_items:
        if item.get("type") != "message":
            continue
        for content_part in item.get("content") or []:
            if content_part.get("type") == "output_text":
                text = str(content_part.get("text", "")).strip()
                if text:
                    text_parts.append(text)

    return "\n".join(text_parts).strip()


def _extract_item_text(item: dict) -> str:
    """Best-effort extraction of assistant text from a finalized item payload."""
    text_parts: list[str] = []

    if item.get("type") != "message":
        return ""

    for content_part in item.get("content") or []:
        part_type = content_part.get("type")
        if part_type in {"output_text", "text"}:
            text = str(content_part.get("text", "")).strip()
            if text:
                text_parts.append(text)
        elif part_type in {"audio", "output_audio"}:
            transcript = str(content_part.get("transcript", "")).strip()
            if transcript:
                text_parts.append(transcript)

    return "\n".join(text_parts).strip()


def _choose_supported_rate(
    pa: pyaudio.PyAudio,
    *,
    is_input: bool,
    device_index: int | None,
) -> int:
    """
    Pick a sample rate the target hardware can actually open.

    The OpenAI Realtime API expects 24kHz PCM, but many ALSA devices do
    not support that rate directly.  We therefore choose a hardware-safe
    rate and resample between device-rate PCM and API-rate PCM.

    Parameters
    ----------
    pa : pyaudio.PyAudio
        Active PortAudio instance.
    is_input : bool
        True for microphone probing, False for speaker probing.
    device_index : int | None
        Specific PyAudio device index, or None for the system default.

    Returns
    -------
    int
        A supported hardware sample rate.

    Raises
    ------
    RuntimeError
        If no usable sample rate is found.
    """
    if device_index is None:
        info = (
            pa.get_default_input_device_info()
            if is_input
            else pa.get_default_output_device_info()
        )
        device_index = int(info["index"])
    else:
        info = pa.get_device_info_by_index(device_index)

    direction = "input" if is_input else "output"
    max_channels_key = "maxInputChannels" if is_input else "maxOutputChannels"

    if int(info.get(max_channels_key, 0)) < 1:
        raise RuntimeError(
            f"Audio device {device_index} ({info.get('name', 'unknown')}) "
            f"does not support {direction}."
        )

    # Prefer 24kHz first, then common USB / Pi-safe rates, then the
    # device's default rate if it is not already in the list.
    candidate_rates = list(DEVICE_RATE_CANDIDATES)
    default_rate = int(float(info.get("defaultSampleRate", SAMPLE_RATE)))
    if default_rate not in candidate_rates:
        candidate_rates.append(default_rate)

    with _suppress_stderr():
        for rate in candidate_rates:
            try:
                if is_input:
                    pa.is_format_supported(
                        rate,
                        input_device=device_index,
                        input_channels=CHANNELS,
                        input_format=PYAUDIO_FORMAT,
                    )
                else:
                    pa.is_format_supported(
                        rate,
                        output_device=device_index,
                        output_channels=CHANNELS,
                        output_format=PYAUDIO_FORMAT,
                    )
                logger.info(
                    "%s device '%s' will use %s Hz",
                    direction.capitalize(),
                    info.get("name", f"device {device_index}"),
                    rate,
                )
                return rate
            except ValueError:
                continue

    raise RuntimeError(
        f"Could not find a supported {direction} sample rate for device "
        f"{device_index} ({info.get('name', 'unknown')})."
    )


async def run_conversation(
    api_key: str,
    model: str = "gpt-realtime",
    voice: str = "marin",
    instructions: str = DEFAULT_INSTRUCTIONS,
    stop_phrase: str = "goodbye",
    vad_threshold: float = 0.25,
    mic_log_every_chunks: int = 10,
    mic_device_index: int | None = None,
    speaker_device_index: int | None = None,
    on_listening: callable = None,
    on_responding: callable = None,
    on_done: callable = None,
    on_error: callable = None,
    on_user_transcript: callable = None,
    on_local_command_ack: callable = None,
    on_assistant_text: callable = None,
) -> None:
    """
    Run a multi-turn voice conversation via OpenAI Realtime API.

    The session stays open in a loop:
      You speak → GPT answers → you speak again → GPT answers → …
    until you say the stop phrase (default "goodbye").

    Parameters
    ----------
    api_key : str
        Your OpenAI API key.
    model : str
        The realtime model to use (e.g. "gpt-realtime").
    voice : str
        The voice GPT speaks with (e.g. "marin", "coral").
    instructions : str
        System prompt for GPT's behavior.
    stop_phrase : str
        Say this to end the conversation (default: "goodbye").
        Matched case-insensitively against the input transcription.
    vad_threshold : float
        Sensitivity for OpenAI's server-side VAD. Lower values make it
        easier for the session to notice that you started speaking.
    mic_log_every_chunks : int
        How often to print RMS / peak mic levels while audio is being
        streamed to OpenAI. 100ms per chunk, so 10 = roughly 1 second.
    mic_device_index : int | None
        PyAudio device index for the microphone. None = system default.
    speaker_device_index : int | None
        PyAudio device index for the speaker. None = system default.
    on_listening : callable
        Called when the mic is open and waiting for you to speak.
        This fires at the START of the session and AFTER each GPT
        response. Use this to set lights to blue.
    on_responding : callable
        Called when GPT starts generating its response.
        Use this to set lights to green.
    on_done : callable
        Called when the entire multi-turn session ends (after you
        say "chat stop" or an error occurs). Use this to turn
        lights off.
    on_error : callable
        Called if an error occurs, receives the error dict.
    on_user_transcript : callable
        Called with the detected user transcript so the local app can
        react to spoken commands such as light controls.
    on_local_command_ack : callable
        Called with a short acknowledgement string when the local app
        handled a spoken command directly and GPT's response should be
        canceled.
    on_assistant_text : callable
        Called with the final assistant reply text so the caller can
        synthesize speech locally instead of using Realtime audio.

    How the async flow works
    ------------------------
    Two tasks run concurrently for the entire session:
      1. stream_mic_to_server: continuously reads mic → base64 →
         WebSocket. The mic stays open the whole time so GPT's
         Server VAD can detect when you start talking again after
         each response.
      2. handle_server_events: processes all WebSocket events.
         On response.done it LOOPS BACK to listening instead of
         returning. It only returns when the stop phrase is
         detected or an error occurs.
    """
    # Build the WebSocket URL with the model name
    url: str = REALTIME_URL.format(model=model)

    # Auth header — same API key as ChatGPT
    headers: dict = {"Authorization": f"Bearer {api_key}"}

    # Create a PyAudio instance (manages audio device connections).
    # PortAudio can print raw ALSA / JACK warnings here, so we mute
    # stderr for the constructor itself.
    with _suppress_stderr():
        pa = pyaudio.PyAudio()

    # This event signals all tasks to stop when we want to end
    # the session (after "chat stop" or on error).
    stop_session = asyncio.Event()

    # This event gates whether mic audio should currently be sent to
    # OpenAI. We pause mic streaming while GPT is speaking so the
    # assistant does not hear its own voice from the room speakers.
    mic_forwarding_enabled = asyncio.Event()
    mic_forwarding_enabled.set()

    try:
        # ── Step 1: Connect to the Realtime API ────────────────────────
        logger.info("Connecting to OpenAI Realtime API (%s)...", model)

        async with websockets.connect(
            url,
            additional_headers=headers,
            # Max message size 20MB (audio chunks can be large)
            max_size=20 * 1024 * 1024,
        ) as ws:

            # ── Step 2: Wait for session.created ───────────────────────
            # The server sends this immediately after connection.
            raw_msg: str = await ws.recv()
            created_event: dict = json.loads(raw_msg)
            logger.info(
                "Session created (id=%s)",
                created_event.get("session", {}).get("id", "unknown"),
            )

            # ── Step 3: Configure the session ──────────────────────────
            # Tell GPT: audio format, voice, VAD mode, personality,
            # AND enable input audio transcription so we can check
            # what the user said and detect "chat stop".
            session_config: dict = {
                "type": "session.update",
                "session": {
                    # Use text output and synthesize speech locally so
                    # every spoken reply can use the same TTS voice.
                    "output_modalities": ["text"],

                    # Enable transcription of user's speech.
                    # This gives us a text version of what you said
                    # so we can check for the stop phrase.
                    "input_audio_transcription": {
                        "model": "gpt-4o-mini-transcription",
                    },

                    # Audio configuration for input and output
                    "audio": {
                        "input": {
                            # PCM format at 24kHz (required by the API)
                            "format": {
                                "type": "audio/pcm",
                                "rate": SAMPLE_RATE,
                            },
                            # Server VAD: GPT detects when you start/stop
                            # talking and auto-triggers a response.
                            "turn_detection": {
                                "type": "server_vad",
                                # Silence duration before VAD triggers (ms)
                                "silence_duration_ms": 500,
                                # How much audio before speech to include
                                "prefix_padding_ms": 300,
                                # Volume threshold for speech detection
                                "threshold": vad_threshold,
                                # Explicitly keep auto-response behavior on.
                                # This avoids ambiguity if API defaults change.
                                "create_response": True,
                                "interrupt_response": True,
                            },
                            # Noise reduction for far-field mic (Pi on desk)
                            "noise_reduction": {
                                "type": "far_field",
                            },
                        },
                        "output": {
                            # Output also as PCM (we'll play it via PyAudio)
                            "format": {
                                "type": "audio/pcm",
                            },
                            # The voice GPT speaks with
                            "voice": voice,
                        },
                    },
                    # System prompt — GPT's personality and rules
                    "instructions": instructions,
                },
            }

            await ws.send(json.dumps(session_config))

            # Wait for session.updated confirmation
            await ws.recv()
            logger.info("Session configured (voice=%s, VAD=server_vad)", voice)

            # ── Step 4: Open mic and speaker audio streams ─────────────
            # Mic stream: records your voice as raw PCM bytes.
            # Stays open for the ENTIRE session (multi-turn).
            # Many USB mics / Pi headphone outputs do NOT support 24kHz
            # directly.  We probe for a supported hardware rate, open the
            # device at that rate, and resample to/from the API's 24kHz.
            mic_rate: int = _choose_supported_rate(
                pa,
                is_input=True,
                device_index=mic_device_index,
            )
            speaker_rate: int = _choose_supported_rate(
                pa,
                is_input=False,
                device_index=speaker_device_index,
            )

            mic_chunk_samples: int = int(mic_rate * CHUNK_DURATION_MS / 1000)
            spk_chunk_samples: int = int(speaker_rate * CHUNK_DURATION_MS / 1000)

            mic_open_kwargs = dict(
                format=PYAUDIO_FORMAT,
                channels=CHANNELS,
                rate=mic_rate,
                input=True,                        # this is an INPUT stream
                frames_per_buffer=mic_chunk_samples,   # buffer size per read
            )
            if mic_device_index is not None:
                mic_open_kwargs["input_device_index"] = mic_device_index
            with _suppress_stderr():
                mic_stream = pa.open(**mic_open_kwargs)

            # Speaker stream: plays GPT's audio response.
            # Also stays open for the entire session.
            spk_open_kwargs = dict(
                format=PYAUDIO_FORMAT,
                channels=CHANNELS,
                rate=speaker_rate,
                output=True,                       # this is an OUTPUT stream
                frames_per_buffer=spk_chunk_samples,
            )
            if speaker_device_index is not None:
                spk_open_kwargs["output_device_index"] = speaker_device_index
            with _suppress_stderr():
                spk_stream = pa.open(**spk_open_kwargs)

            # ratecv() returns a state object that must be passed back on
            # each call so the resampler stays continuous across chunks.
            # Store both states in a shared dict so nested coroutines can
            # update them without any Python scoping surprises.
            resample_state: dict[str, object | None] = {
                "mic": None,
                "speaker": None,
            }

            # Buffer the user's spoken audio for the current turn. We only
            # use this if OpenAI fails to emit input transcription events,
            # so the app can still detect the explicit "chat stop" command.
            user_turn_audio = bytearray()
            capture_user_turn_audio: bool = False
            saw_openai_input_transcript: bool = False
            pending_local_command_ack: str | None = None
            suppress_response_audio: bool = False
            assistant_response_text_parts: list[str] = []

            # Notify caller that we're ready to listen (lights → blue)
            if on_listening:
                on_listening()

            logger.info(
                "🎤 Mic open — say something! (say '%s' to end, VAD=%.2f)",
                stop_phrase,
                vad_threshold,
            )

            # ── Step 5: Run mic streaming + event handling together ────
            # Both tasks run for the ENTIRE multi-turn session.
            # The mic keeps streaming so GPT can always hear when
            # you start talking again between turns.

            async def stream_mic_to_server() -> None:
                """
                Continuously stream mic audio to GPT over WebSocket.

                Reads small chunks (100ms) of PCM audio from PyAudio,
                base64-encodes them, and sends them over the WebSocket
                as input_audio_buffer.append events.

                Unlike single-turn mode, the mic NEVER stops — it
                stays open between turns so GPT's Server VAD can
                detect when you start talking again. This runs until
                stop_session is set.
                """
                nonlocal capture_user_turn_audio

                loop = asyncio.get_event_loop()
                chunk_counter: int = 0

                while not stop_session.is_set():
                    # If GPT is currently speaking, do NOT forward room
                    # audio back into the session. This prevents the
                    # assistant from hearing its own output through the
                    # speaker and responding to itself.
                    if not mic_forwarding_enabled.is_set():
                        await asyncio.sleep(0.05)
                        continue

                    # Read audio from the microphone.
                    # This is a BLOCKING call, so we run it in a thread
                    # to avoid freezing the async event loop.
                    audio_bytes: bytes = await loop.run_in_executor(
                        None,
                        lambda: mic_stream.read(
                            mic_chunk_samples,
                            exception_on_overflow=False,
                        ),
                    )

                    # Log the raw mic level periodically so we can verify
                    # that the Realtime path is receiving actual speech,
                    # not just opening the device successfully.
                    chunk_counter += 1
                    if mic_log_every_chunks > 0 and chunk_counter % mic_log_every_chunks == 0:
                        rms = audioop.rms(audio_bytes, SAMPLE_WIDTH)
                        peak = audioop.max(audio_bytes, SAMPLE_WIDTH)
                        logger.info("🎚️ Realtime mic level: rms=%s peak=%s", rms, peak)

                    # Convert device-rate PCM → 24kHz PCM for OpenAI.
                    if mic_rate != SAMPLE_RATE:
                        audio_bytes, resample_state["mic"] = audioop.ratecv(
                            audio_bytes,
                            SAMPLE_WIDTH,
                            CHANNELS,
                            mic_rate,
                            SAMPLE_RATE,
                            resample_state["mic"],
                        )

                    # Keep a copy of the user's current turn audio so we
                    # can run a local stop-phrase fallback transcription if
                    # the Realtime server never sends input transcript events.
                    if capture_user_turn_audio:
                        user_turn_audio.extend(audio_bytes)

                    # Base64-encode the raw PCM bytes
                    audio_b64: str = base64.b64encode(audio_bytes).decode("ascii")

                    # Send to GPT's input audio buffer
                    try:
                        await ws.send(json.dumps({
                            "type": "input_audio_buffer.append",
                            "audio": audio_b64,
                        }))
                    except websockets.ConnectionClosed:
                        # Connection closed — stop streaming
                        break

                    # Yield control so the event handler can process messages
                    await asyncio.sleep(0)

            async def handle_server_events() -> None:
                """
                Process events from the Realtime API server.

                This is the MAIN control loop for multi-turn conversation.

                Key events:
                - input_audio_buffer.speech_started: you started talking
                - input_audio_buffer.speech_stopped: you stopped talking
                - response.created: GPT is generating a response
                - response.output_audio.delta: a chunk of GPT's audio
                - response.done: GPT finished its response
                   → In multi-turn mode, this LOOPS BACK to listening
                     instead of ending the session.
                - conversation.item.input_audio_transcription.completed:
                   → Contains a text transcript of what you said.
                   → We check this for the stop phrase ("chat stop").
                - error: something went wrong

                The function only returns (ending the session) when:
                  1. The stop phrase is detected and GPT finishes
                     its goodbye response, OR
                  2. An error occurs, OR
                  3. The WebSocket connection closes.
                """
                nonlocal capture_user_turn_audio, saw_openai_input_transcript
                nonlocal pending_local_command_ack, suppress_response_audio
                nonlocal assistant_response_text_parts

                # Flag: set to True when we detect the stop phrase
                # in the user's speech. After GPT finishes its goodbye
                # response, we'll end the session.
                should_stop: bool = False

                async for raw_msg in ws:
                    event: dict = json.loads(raw_msg)
                    event_type: str = event.get("type", "")

                    # ── User started speaking ──────────────────────────
                    if event_type == "input_audio_buffer.speech_started":
                        user_turn_audio.clear()
                        capture_user_turn_audio = True
                        saw_openai_input_transcript = False
                        logger.info("🗣️ OpenAI detected speech start.")

                    # ── User stopped speaking ──────────────────────────
                    elif event_type == "input_audio_buffer.speech_stopped":
                        capture_user_turn_audio = False
                        logger.info("Speech ended — GPT is thinking...")

                        # Fallback: if OpenAI did not emit an input
                        # transcription event for this turn, run a local
                        # transcript pass just to catch the explicit stop
                        # phrase. This keeps normal conversation on
                        # Realtime, but makes stop detection more reliable.
                        if not saw_openai_input_transcript and user_turn_audio:
                            loop = asyncio.get_event_loop()
                            logger.info("Trying fallback transcription for stop phrase...")
                            fallback_text = await loop.run_in_executor(
                                None,
                                _fallback_transcribe,
                                bytes(user_turn_audio),
                                api_key,
                            )
                            if fallback_text:
                                logger.info(
                                    "📝 Fallback heard: \"%s\"",
                                    fallback_text,
                                )
                                if on_user_transcript:
                                    local_ack = on_user_transcript(fallback_text)
                                    if local_ack:
                                        pending_local_command_ack = str(local_ack)
                                if _contains_stop_phrase(fallback_text, stop_phrase):
                                    logger.info(
                                        "🛑 Stop phrase '%s' detected by fallback STT! "
                                        "Ending session immediately...",
                                        stop_phrase,
                                    )
                                    stop_session.set()
                                    return
                            else:
                                logger.info(
                                    "Fallback transcription returned no text; allowing "
                                    "the server response to continue."
                                )

                    # ── Transcription of what user said ────────────────
                    # This is the text version of the user's audio input.
                    # We use it to detect the stop phrase ("chat stop").
                    elif event_type == "conversation.item.input_audio_transcription.completed":
                        saw_openai_input_transcript = True
                        transcript: str = event.get("transcript", "").strip()
                        logger.info("📝 You said: \"%s\"", transcript)

                        if on_user_transcript and transcript:
                            local_ack = on_user_transcript(transcript)
                            if local_ack:
                                pending_local_command_ack = str(local_ack)

                        # Check if the stop phrase is in the transcript
                        # (case-insensitive comparison)
                        if _contains_stop_phrase(transcript, stop_phrase):
                            logger.info(
                                "🛑 Stop phrase '%s' detected! "
                                "Ending session immediately...",
                                stop_phrase,
                            )
                            stop_session.set()
                            return

                    # ── GPT is generating a response ───────────────────
                    elif event_type == "response.created":
                        assistant_response_text_parts = []

                        if pending_local_command_ack:
                            logger.info("💡 Canceling GPT response because a local command was handled.")
                            suppress_response_audio = True
                            mic_forwarding_enabled.clear()
                            await ws.send(json.dumps({"type": "response.cancel"}))

                            if on_local_command_ack:
                                loop = asyncio.get_event_loop()
                                await loop.run_in_executor(
                                    None,
                                    on_local_command_ack,
                                    pending_local_command_ack,
                                )

                            pending_local_command_ack = None
                            mic_forwarding_enabled.set()
                            if on_listening:
                                on_listening()
                            continue

                        # Pause mic forwarding while GPT is talking so
                        # speaker audio does not get looped back in.
                        mic_forwarding_enabled.clear()

                        # Notify caller (e.g. set lights to green)
                        if on_responding:
                            on_responding()

                        logger.info("💬 GPT is responding...")

                    # ── A chunk of GPT's text response ───────────────
                    elif event_type == "response.text.delta":
                        text_delta: str = event.get("delta", "")
                        if text_delta:
                            assistant_response_text_parts.append(text_delta)

                    elif event_type == "response.text.done":
                        text_value: str = str(event.get("text", "")).strip()
                        if text_value and not assistant_response_text_parts:
                            assistant_response_text_parts.append(text_value)

                    elif event_type == "response.audio_transcript.delta":
                        text_delta: str = event.get("delta", "")
                        if text_delta:
                            assistant_response_text_parts.append(text_delta)

                    elif event_type == "response.audio_transcript.done":
                        text_value: str = str(event.get("transcript", "")).strip()
                        if text_value and not assistant_response_text_parts:
                            assistant_response_text_parts.append(text_value)

                    elif event_type in (
                        "response.output_item.done",
                        "conversation.item.done",
                    ):
                        item_text = _extract_item_text(event.get("item", {}))
                        if item_text and not assistant_response_text_parts:
                            assistant_response_text_parts.append(item_text)

                    elif event_type == "response.content_part.done":
                        part = event.get("part", {})
                        part_type = part.get("type")
                        if part_type in {"output_text", "text"}:
                            text_value: str = str(part.get("text", "")).strip()
                            if text_value and not assistant_response_text_parts:
                                assistant_response_text_parts.append(text_value)
                        elif part_type in {"audio", "output_audio"}:
                            transcript = str(part.get("transcript", "")).strip()
                            if transcript and not assistant_response_text_parts:
                                assistant_response_text_parts.append(transcript)

                    # ── A chunk of GPT's audio response ────────────────
                    elif event_type in (
                        "response.output_audio.delta",
                        "response.audio.delta",
                    ):
                        # Realtime audio is intentionally ignored so all
                        # spoken replies go through the local TTS voice.
                        continue

                    # ── GPT finished its response ──────────────────────
                    elif event_type == "response.done":
                        if suppress_response_audio:
                            suppress_response_audio = False
                            assistant_response_text_parts = []
                            mic_forwarding_enabled.set()
                            logger.info("✅ Local command handled — listening again...")
                            if on_listening:
                                on_listening()
                            continue

                        assistant_text = "".join(assistant_response_text_parts).strip()
                        if not assistant_text:
                            assistant_text = _extract_response_text(event.get("response", {}))
                        if assistant_text:
                            logger.info("Assistant text captured for local TTS: %s", assistant_text[:120])
                        else:
                            logger.warning("Realtime response completed without extractable assistant text.")

                        if assistant_text and on_assistant_text:
                            loop = asyncio.get_event_loop()
                            await loop.run_in_executor(
                                None,
                                on_assistant_text,
                                assistant_text,
                            )

                        # GPT finished speaking; allow the mic to stream
                        # again for the next user turn.
                        mic_forwarding_enabled.set()
                        assistant_response_text_parts = []

                        if should_stop:
                            logger.info("✅ Stop phrase handled — ending session.")
                            stop_session.set()
                            return
                        else:
                            # Multi-turn: GPT is done with this turn.
                            # Go back to listening for the next question!
                            logger.info(
                                "✅ Response complete — listening again... "
                                "(say '%s' to end)", stop_phrase,
                            )
                            # Notify caller (e.g. set lights back to blue)
                            if on_listening:
                                on_listening()

                    # ── Error from the server ──────────────────────────
                    elif event_type == "error":
                        mic_forwarding_enabled.set()
                        error_info: dict = event.get("error", {})
                        error_message = str(error_info.get("message", event))
                        if "Cancellation failed: no active response found" in error_message:
                            suppress_response_audio = False
                            logger.warning(
                                "Ignoring benign response.cancel race: %s",
                                error_message,
                            )
                            if on_listening:
                                on_listening()
                            continue
                        logger.error(
                            "Realtime API error: %s",
                            error_message,
                        )
                        if on_error:
                            on_error(error_info)
                        stop_session.set()
                        return

                    # ── Session config updated (already handled above) ─
                    elif event_type == "session.updated":
                        pass

                    # ── Any other event ────────────────────────────────
                    else:
                        logger.debug("Event: %s", event_type)

            # Launch both tasks concurrently:
            #   - stream_mic_to_server: mic → WebSocket (runs entire session)
            #   - handle_server_events: WebSocket → speaker (controls the loop)
            mic_task = asyncio.create_task(stream_mic_to_server())
            event_task = asyncio.create_task(handle_server_events())

            # Wait until either task finishes. Normally the server-event
            # task decides when the session ends, but if the mic-streaming
            # task crashes first we want to surface that IMMEDIATELY
            # instead of hanging forever with an open session.
            done, pending = await asyncio.wait(
                {mic_task, event_task},
                return_when=asyncio.FIRST_EXCEPTION,
            )

            # Re-raise task failures so they show up clearly in the log.
            for finished_task in done:
                task_error = finished_task.exception()
                if task_error is not None:
                    raise task_error

            # If the server-event task completed cleanly (for example after
            # "chat stop"), wait for it here so any return/cleanup logic is
            # fully honored before we cancel the mic task below.
            if event_task in done:
                await event_task

            # Signal the mic task to stop and cancel it
            stop_session.set()
            for pending_task in pending:
                pending_task.cancel()
            try:
                await mic_task
            except asyncio.CancelledError:
                pass  # expected — we cancelled it

            # ── Step 6: Clean up audio streams ─────────────────────────
            mic_stream.stop_stream()
            mic_stream.close()
            spk_stream.stop_stream()
            spk_stream.close()

            logger.info("Audio streams closed.")

    except websockets.ConnectionClosed as err:
        logger.error("WebSocket connection closed unexpectedly: %s", err)
        if on_error:
            on_error({"message": str(err)})

    except Exception as err:
        logger.error("Realtime conversation failed: %s", err)
        if on_error:
            on_error({"message": str(err)})

    finally:
        # Always clean up PyAudio, even if something crashed
        pa.terminate()

        # Notify caller that the whole session is done (lights off, etc.)
        if on_done:
            on_done()

        logger.info("Realtime session ended.")
