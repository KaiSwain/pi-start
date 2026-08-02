# ============================================================
# devices/microphone.py — Wake Word Detection
# ============================================================
# Listens for the wake word using the local openWakeWord library.
#
# This module is ONLY used for wake word detection.
# Once the wake word is heard, the Realtime API takes over
# (it has its own built-in mic streaming via PyAudio).
#
# System requirements:
#   pip install openwakeword PyAudio
#   sudo apt install portaudio19-dev python3-pyaudio flac
#
# Usage:
#   from devices.microphone import Microphone
#   mic = Microphone(settings)
#   if mic.listen_for_wake_word():
#       print("Wake word detected!")
# ============================================================
from __future__ import annotations

import os                               # for stderr suppression
import time                             # local debounce timing
import warnings                         # silence noisy optional runtime warnings
from contextlib import contextmanager   # clean fd-redirect helper

import numpy as np                      # openWakeWord expects int16 numpy frames
import pyaudio                          # direct microphone capture for wake word

from config.settings import Settings    # type hint
from core.logger import get_logger      # project logger

# openWakeWord is optional — if not installed, the voice assistant
# simply won't activate (alarm still works).
try:
    from openwakeword.model import Model as OpenWakeWordModel
except ImportError:
    OpenWakeWordModel = None  # type: ignore[assignment]

# Logger tagged "microphone"
logger = get_logger("microphone")

# openWakeWord expects 16kHz mono PCM and is most efficient with
# 1280-sample (80 ms) frames.
OWW_SAMPLE_RATE: int = 16_000
OWW_CHANNELS: int = 1
OWW_CHUNK_SAMPLES: int = 1_280
OWW_FORMAT: int = pyaudio.paInt16


@contextmanager
def _suppress_stderr():
    """
    Temporarily redirect fd 2 → /dev/null.

    JACK prints "Cannot connect to server" directly to the raw stderr
    file descriptor every time PyAudio opens / queries a device.
    We mute it for the duration of noisy operations, then restore it
    so Python's own logging and tracebacks keep working.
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


class Microphone:
    """
    Listens for the wake word using local openWakeWord inference.

    Only used for wake word detection. The actual conversation
    is handled by the OpenAI Realtime API which has its own
    mic access via PyAudio.

    Parameters
    ----------
    settings : Settings
        Application settings (wake_word, mic_device_index, etc.).
    """

    def __init__(self, settings: Settings) -> None:
        """
        Set up the local wake-word model and microphone stream manager.

        Parameters
        ----------
        settings : Settings
            The application settings.
        """
        self.settings: Settings = settings
        self.mic_device_index: int | None = settings.mic_device_index
        self.preferred_mic_device_name: str | None = settings.mic_device_name
        self.model_name: str = settings.openwakeword_model
        self.detect_phrase: str = self.model_name.replace("_", " ")
        self.activation_threshold: float = settings.openwakeword_threshold
        self.audio: pyaudio.PyAudio | None = None
        self.stream: pyaudio.Stream | None = None
        self.chunk_counter: int = 0
        self.last_activation_time: float = 0.0
        self.selected_mic_device_name: str | None = None

        if OpenWakeWordModel is None:
            self.model = None
            logger.warning(
                "openwakeword not installed. Wake word detection disabled. "
                "Install with: pip install openwakeword PyAudio"
            )
            return

        try:
            with _suppress_stderr():
                self.audio = pyaudio.PyAudio()

            self.mic_device_index = self._resolve_input_device_index(
                self.mic_device_index,
            )

            # openWakeWord emits noisy optional-provider warnings on some
            # systems (for example CUDA on a Pi). They are harmless here.
            self.model = self._create_openwakeword_model()

            available_models = list(self.model.models.keys())
            if self.model_name not in available_models:
                raise ValueError(
                    "Configured OPENWAKEWORD_MODEL '%s' is not available. "
                    "Built-in models on this install: %s"
                    % (self.model_name, ", ".join(available_models))
                )

            # Keep logs honest if the human-readable WAKE_WORD text and the
            # actual openWakeWord model phrase drift apart.
            if settings.wake_word.lower().strip() != self.detect_phrase:
                logger.warning(
                    "WAKE_WORD='%s' does not match openWakeWord model '%s'. "
                    "Listening for '%s'.",
                    settings.wake_word,
                    self.model_name,
                    self.detect_phrase,
                )

            logger.info(
                "Microphone ready for local wake word detection "
                "(device_index=%s, device_name=%s, model=%s, threshold=%.2f)",
                self.mic_device_index,
                self.selected_mic_device_name,
                self.model_name,
                self.activation_threshold,
            )
        except Exception as err:
            self.model = None
            logger.error("Failed to initialize openWakeWord: %s", err)

    def _create_openwakeword_model(self):
        """
        Create the openWakeWord model with a safe fallback path.

        The optional Speex noise-suppression plugin is useful but not
        always installed on Raspberry Pi systems. If the user enabled it
        but the dependency is missing, we transparently retry without it
        so the wake-word backend still works.
        """
        model_kwargs = dict(
            enable_speex_noise_suppression=self.settings.openwakeword_noise_suppression,
            vad_threshold=self.settings.openwakeword_vad_threshold,
        )

        # openwakeword 0.4.0 loads its built-in models by default when no
        # explicit model paths are provided. That is exactly what we want
        # for built-in phrases like hey_jarvis or hey_mycroft.
        if os.path.exists(self.model_name):
            model_kwargs["wakeword_model_paths"] = [self.model_name]

        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore",
                message="Specified provider 'CUDAExecutionProvider'",
            )
            try:
                with _suppress_stderr():
                    return OpenWakeWordModel(**model_kwargs)
            except Exception as err:
                if (
                    self.settings.openwakeword_noise_suppression
                    and "speexdsp_ns" in str(err)
                ):
                    logger.warning(
                        "Speex noise suppression is enabled but the optional "
                        "'speexdsp_ns' package is missing. Retrying without it."
                    )
                    model_kwargs["enable_speex_noise_suppression"] = False
                    with _suppress_stderr():
                        return OpenWakeWordModel(**model_kwargs)
                raise

    @property
    def is_available(self) -> bool:
        """
        Check if the wake word detection system is ready.

        Returns
        -------
        bool
            True if openWakeWord and PyAudio initialized correctly.
        """
        return self.model is not None and self.audio is not None

    def _resolve_input_device_index(self, requested_index: int | None) -> int | None:
        if self.audio is None:
            return requested_index

        def get_info(index: int) -> dict | None:
            try:
                return self.audio.get_device_info_by_index(index)
            except Exception:
                return None

        def supports_input(info: dict | None) -> bool:
            if not info:
                return False
            return int(info.get("maxInputChannels", 0)) >= OWW_CHANNELS

        def normalize_name(value: str) -> str:
            return " ".join(value.lower().split())

        def can_open_input(index: int) -> bool:
            if self.audio is None:
                return False

            try:
                with _suppress_stderr():
                    probe_stream = self.audio.open(
                        format=OWW_FORMAT,
                        channels=OWW_CHANNELS,
                        rate=OWW_SAMPLE_RATE,
                        input=True,
                        input_device_index=index,
                        frames_per_buffer=OWW_CHUNK_SAMPLES,
                    )
                probe_stream.close()
                return True
            except Exception:
                return False

        preferred_name = normalize_name(self.preferred_mic_device_name) if self.preferred_mic_device_name else None
        if preferred_name:
            device_count = self.audio.get_device_count()
            for index in range(device_count):
                info = get_info(index)
                if not supports_input(info) or not can_open_input(index):
                    continue

                candidate_name = str(info.get("name", index))
                if preferred_name not in normalize_name(candidate_name):
                    continue

                self.selected_mic_device_name = candidate_name
                logger.info(
                    "Using preferred microphone device index=%s name=%s",
                    index,
                    candidate_name,
                )
                return index

            logger.warning(
                "Preferred MIC_DEVICE_NAME='%s' was not found as a usable input device. Falling back to index/auto selection.",
                self.preferred_mic_device_name,
            )

        requested_info = get_info(requested_index) if requested_index is not None else None
        if (
            requested_index is not None
            and supports_input(requested_info)
            and can_open_input(requested_index)
        ):
            self.selected_mic_device_name = str(requested_info.get("name", requested_index))
            return requested_index

        if requested_index is not None:
            logger.warning(
                "Configured MIC_DEVICE_INDEX=%s is not a usable input device. Falling back to the first working input.",
                requested_index,
            )

        device_count = self.audio.get_device_count()
        for index in range(device_count):
            info = get_info(index)
            if not supports_input(info) or not can_open_input(index):
                continue

            self.selected_mic_device_name = str(info.get("name", index))
            logger.info(
                "Using fallback microphone device index=%s name=%s",
                index,
                self.selected_mic_device_name,
            )
            return index

        self.selected_mic_device_name = None
        logger.warning("No usable input-capable microphone device was found.")
        return requested_index

    def _open_stream(self) -> None:
        """
        Lazily open the PyAudio input stream used for wake-word frames.

        The stream stays open during standby for low latency, then gets
        closed as soon as the wake word fires so the OpenAI Realtime
        session can take ownership of the microphone device.
        """
        if self.stream is not None or self.audio is None:
            return

        open_kwargs = dict(
            format=OWW_FORMAT,
            channels=OWW_CHANNELS,
            rate=OWW_SAMPLE_RATE,
            input=True,
            frames_per_buffer=OWW_CHUNK_SAMPLES,
        )
        if self.mic_device_index is not None:
            open_kwargs["input_device_index"] = self.mic_device_index

        with _suppress_stderr():
            self.stream = self.audio.open(**open_kwargs)

    def _close_stream(self) -> None:
        """
        Close the standby wake-word audio stream if it is open.
        """
        if self.stream is None:
            return

        try:
            self.stream.stop_stream()
            self.stream.close()
        finally:
            self.stream = None

    def release(self) -> None:
        """
        Public helper to release the standby microphone stream.

        This is used when another audio path, such as an alarm-triggered
        Realtime session, needs to take ownership of the mic safely.
        """
        self._close_stream()

    def suppress_for(self, seconds: float) -> None:
        """
        Suppress new wake-word triggers for a short period.

        This is useful right after a session ends so trailing speaker
        audio or a stop phrase like "bye jarvis" does not immediately
        retrigger the wake-word detector.
        """
        if seconds <= 0:
            return

        self.last_activation_time = time.monotonic() + seconds
        logger.info("Wake-word detection suppressed for %.2fs", seconds)

    def calibrate(self, duration: float = 1.0) -> None:
        """
        Prime the local wake-word pipeline before standby begins.

        openWakeWord does not rely on transcript-based ambient-noise
        calibration like the old Google STT approach. Instead, we simply
        open the stream, feed a short amount of room audio through the
        model, and reset the model state so standby starts cleanly.

        Parameters
        ----------
        duration : float
            Seconds of room audio to read and discard (default 1.0).
        """
        if not self.is_available:
            return

        logger.info(
            "Priming local wake-word detector (%.1fs, model=%s)...",
            duration,
            self.model_name,
        )

        self._open_stream()
        if self.stream is None or self.model is None:
            return

        frame_count = max(1, int((duration * OWW_SAMPLE_RATE) / OWW_CHUNK_SAMPLES))
        for _ in range(frame_count):
            audio_bytes = self.stream.read(OWW_CHUNK_SAMPLES, exception_on_overflow=False)
            audio_frame = np.frombuffer(audio_bytes, dtype=np.int16)
            self.model.predict(audio_frame)

        self.model.reset()
        self.chunk_counter = 0

        logger.info(
            "Wake-word detector primed. phrase='%s' threshold=%.2f vad=%.2f",
            self.detect_phrase,
            self.activation_threshold,
            self.settings.openwakeword_vad_threshold,
        )

    def listen_for_wake_word(self) -> bool:
        """
        Read one local audio frame and score it with openWakeWord.

        Unlike the old transcript-based approach, this is a pure local
        classifier. Each call reads an 80 ms frame, gets a wake-word
        score from openWakeWord, logs useful diagnostics, and returns
        True only when the configured activation threshold is crossed.

        Returns
        -------
        bool
            True if the local wake-word model fired.
        """
        if not self.is_available:
            return False

        try:
            self._open_stream()
            if self.stream is None or self.model is None:
                return False

            audio_bytes = self.stream.read(
                OWW_CHUNK_SAMPLES,
                exception_on_overflow=False,
            )
            audio_frame = np.frombuffer(audio_bytes, dtype=np.int16)

            prediction: dict[str, float] = self.model.predict(
                audio_frame,
                threshold={self.model_name: self.activation_threshold},
            )
            score: float = float(prediction.get(self.model_name, 0.0))

            self.chunk_counter += 1
            log_every = max(1, self.settings.openwakeword_log_every_frames)
            if score >= (self.activation_threshold * 0.5) or self.chunk_counter % log_every == 0:
                logger.info(
                    "🎯 Wake-word score (%s): %.3f",
                    self.detect_phrase,
                    score,
                )

            if score >= self.activation_threshold:
                now = time.monotonic()
                seconds_since_last_activation = now - self.last_activation_time

                # openwakeword 0.4.0 does not support debounce_time in
                # Model.predict(), so we enforce a simple cooldown here.
                if seconds_since_last_activation < self.settings.openwakeword_debounce_time:
                    logger.info(
                        "⏱️ Wake word score crossed threshold again, but still in cooldown "
                        "(%.2fs < %.2fs).",
                        seconds_since_last_activation,
                        self.settings.openwakeword_debounce_time,
                    )
                    return False

                logger.info(
                    "🎤 Wake word detected by openWakeWord! phrase='%s' score=%.3f",
                    self.detect_phrase,
                    score,
                )
                self.last_activation_time = now
                self.model.reset()
                self._close_stream()
                self.chunk_counter = 0
                return True

            return False

        except Exception as err:
            # Catch-all so the wake word loop never crashes
            logger.error("Microphone error: %s", err)
            self._close_stream()
            return False
