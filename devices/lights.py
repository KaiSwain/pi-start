# ============================================================
# devices/lights.py — WLED Smart Light Controller
# ============================================================
# Controls a WLED-powered LED strip over HTTP.
#
# WLED exposes a JSON API at http://<ip>/json/state that
# accepts POST requests to change colors, brightness, and
# effects.  This module wraps those HTTP calls into simple
# Python methods like set_blue(), set_green(), turn_off().
#
# Usage:
#   from devices.lights import LightsController
#   lights = LightsController(settings)
#   lights.set_blue()        # solid blue
#   lights.set_green()       # solid green
#   lights.turn_off()        # LEDs off
# ============================================================
from __future__ import annotations

import json                     # to serialize payloads to JSON
import time                     # short confirmation pulse timing
from urllib import error as urlerror   # for catching HTTP errors
from urllib import request as urlrequest  # stdlib HTTP client (no deps)
from urllib.parse import urlsplit, urlunsplit

from config.settings import Settings    # type hint for settings
from core.logger import get_logger      # project logger

# Create a logger tagged "lights" — messages appear as [lights] in output
logger = get_logger("lights")


class LightsController:
    """
    Sends commands to a WLED LED controller over its JSON API.

    Parameters
    ----------
    settings : Settings
        The application settings (must include settings.wled_url).

    Attributes
    ----------
    url : str
        The full WLED JSON state endpoint URL.
    """

    def __init__(self, settings: Settings) -> None:
        """
        Store the WLED URL from settings.

        Parameters
        ----------
        settings : Settings
            The application settings containing wled_url.
        """
        # The WLED endpoint we'll POST to for every light change
        self.url: str = settings.wled_url
        self.preset_aliases: dict[str, int] = settings.wled_preset_aliases
        self._effects_cache: dict[str, tuple[int, str]] = {}
        self.ledfx = None  # Set after creation to coordinate with LedFx

    @staticmethod
    def _normalize_name(name: str) -> str:
        return " ".join(name.lower().replace("_", " ").replace("-", " ").split())

    def _build_url(self, path: str) -> str:
        parts = urlsplit(self.url)
        return urlunsplit((parts.scheme, parts.netloc, path, "", ""))

    def _fetch_json(self, path: str) -> list | dict | None:
        req = urlrequest.Request(
            self._build_url(path),
            headers={"Accept": "application/json"},
            method="GET",
        )

        try:
            with urlrequest.urlopen(req, timeout=5) as response:
                return json.loads(response.read().decode("utf-8"))
        except urlerror.URLError as err:
            logger.error("WLED metadata connection error: %s", err)
        except Exception as err:
            logger.error("WLED metadata error: %s", err)

        return None

    # ── Private Helpers ─────────────────────────────────────────────────

    def _pause_ledfx(self) -> None:
        """Deactivate the LedFx virtual so it stops overwriting WLED."""
        if self.ledfx is None:
            return
        try:
            self.ledfx.deactivate_virtual()
        except Exception as err:
            logger.debug("Could not pause LedFx: %s", err)

    def _send(self, payload: dict) -> bool:
        """
        POST a JSON payload to the WLED controller.

        Parameters
        ----------
        payload : dict
            The WLED JSON state object, e.g.
            {"on": True, "bri": 255, "seg": [{"col": [[0,0,255]]}]}

        Returns
        -------
        bool
            True if the request succeeded, False otherwise.
        """
        # Stop LedFx streaming before any direct WLED command
        self._pause_ledfx()

        # Encode the Python dict as a UTF-8 JSON byte string
        data: bytes = json.dumps(payload).encode("utf-8")

        # Build an HTTP POST request with a JSON content type
        req = urlrequest.Request(
            self.url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            # Send the request with a 5-second timeout
            with urlrequest.urlopen(req, timeout=5) as response:
                # Check for HTTP error status codes (400+)
                if response.status >= 400:
                    logger.error(
                        "WLED HTTP %s for payload %s", response.status, payload,
                    )
                    return False
        except urlerror.URLError as err:
            # Network-level errors (DNS failure, connection refused, etc.)
            logger.error("WLED connection error: %s", err)
            return False
        except Exception as err:
            # Catch-all for unexpected errors so the app doesn't crash
            logger.error("WLED unexpected error: %s", err)
            return False

        return True

    def get_effects(self, refresh: bool = False) -> dict[str, tuple[int, str]]:
        if self._effects_cache and not refresh:
            return self._effects_cache

        payload = self._fetch_json("/json/eff")
        if not isinstance(payload, list):
            return self._effects_cache

        effects: dict[str, tuple[int, str]] = {}
        for index, effect_name in enumerate(payload):
            if not isinstance(effect_name, str):
                continue

            effects[self._normalize_name(effect_name)] = (index, effect_name)

        self._effects_cache = effects
        return self._effects_cache

    def resolve_effect(self, effect_name_or_id: str) -> tuple[int, str] | None:
        normalized = self._normalize_name(effect_name_or_id)
        if normalized.isdigit():
            return int(normalized), normalized

        effects = self.get_effects()
        if normalized in effects:
            return effects[normalized]

        for name, effect in effects.items():
            if normalized in name or name in normalized:
                return effect

        return None

    # ── Public Color Methods ────────────────────────────────────────────

    def set_color(self, r: int, g: int, b: int, brightness: int = 255) -> bool:
        """
        Set every LED to a solid color.

        Parameters
        ----------
        r : int
            Red channel (0–255).
        g : int
            Green channel (0–255).
        b : int
            Blue channel (0–255).
        brightness : int
            Overall brightness (0–255, default 255 = max).

        Returns
        -------
        bool
            True if the command was accepted by WLED.
        """
        payload: dict = {
            "on": True,                              # turn the strip on
            "bri": max(1, min(255, brightness)),     # clamp brightness 1-255
            "seg": [                                 # segment 0 (the whole strip)
                {
                    "fx": 0,                         # effect 0 = solid color
                    "col": [[r, g, b]],              # primary color
                },
            ],
        }
        logger.info(
            "Setting lights to RGB(%s, %s, %s) brightness=%s", r, g, b, brightness,
        )
        return self._send(payload)

    def set_brightness(self, brightness: int) -> bool:
        """
        Set the overall brightness while keeping the current color/effect.

        Parameters
        ----------
        brightness : int
            Brightness from 1 to 255.

        Returns
        -------
        bool
            True if the command was accepted by WLED.
        """
        clamped_brightness = max(1, min(255, brightness))
        logger.info("Lights brightness → %s", clamped_brightness)
        return self._send({"on": True, "bri": clamped_brightness})

    def set_brightness_percent(self, percent: int) -> bool:
        """
        Set brightness using a human-friendly percentage.

        Parameters
        ----------
        percent : int
            Desired brightness from 1 to 100 percent.

        Returns
        -------
        bool
            True if the command was accepted by WLED.
        """
        clamped_percent = max(1, min(100, percent))
        brightness = max(1, round((clamped_percent / 100) * 255))
        logger.info("Lights brightness percent → %s%% (%s)", clamped_percent, brightness)
        return self.set_brightness(brightness)

    def set_effect(self, effect_name_or_id: str, brightness: int | None = None) -> bool:
        effect = self.resolve_effect(effect_name_or_id)
        if effect is None:
            logger.error("Unknown WLED effect: %s", effect_name_or_id)
            return False

        effect_id, display_name = effect
        payload: dict = {
            "on": True,
            "seg": [{"fx": effect_id}],
        }
        if brightness is not None:
            payload["bri"] = max(1, min(255, brightness))

        logger.info("Lights effect → %s (%s)", display_name, effect_id)
        return self._send(payload)

    def apply_preset(self, preset_name_or_id: str | int) -> bool:
        preset_id: int | None
        if isinstance(preset_name_or_id, int):
            preset_id = preset_name_or_id
        else:
            normalized = self._normalize_name(str(preset_name_or_id))
            if normalized.isdigit():
                preset_id = int(normalized)
            else:
                preset_id = self.preset_aliases.get(normalized)

        if preset_id is None or preset_id <= 0:
            logger.error("Unknown WLED preset: %s", preset_name_or_id)
            return False

        logger.info("Lights preset → %s", preset_id)
        return self._send({"on": True, "ps": preset_id})

    def dim(self) -> bool:
        """
        Set the lights to a comfortably dim level.

        Returns True if the command was accepted.
        """
        logger.info("Lights → DIM")
        return self.set_brightness(80)

    def brighten(self) -> bool:
        """
        Set the lights to a brighter everyday level.

        Returns True if the command was accepted.
        """
        logger.info("Lights → BRIGHT")
        return self.set_brightness(220)

    def set_blue(self, brightness: int = 255) -> bool:
        """
        Set lights to solid blue.
        Used when the voice assistant is LISTENING to your command.

        Returns True if the command was accepted.
        """
        logger.info("Lights → BLUE (listening)")
        return self.set_color(0, 0, 255, brightness)

    def set_green(self, brightness: int = 255) -> bool:
        """
        Set lights to solid green.
        Used when the voice assistant is SPEAKING the answer.

        Returns True if the command was accepted.
        """
        logger.info("Lights → GREEN (answering)")
        return self.set_color(0, 255, 0, brightness)

    def set_red(self, brightness: int = 255) -> bool:
        """
        Set lights to solid red.
        Used for the strong morning wake-up routine.

        Returns True if the command was accepted.
        """
        logger.info("Lights → RED (wake-up)")
        return self.set_color(255, 0, 0, brightness)

    def set_warm_white(self, brightness: int = 180) -> bool:
        """
        Set lights to a warm white (amber tone).
        Used as a soft sunrise wake-up color.

        Returns True if the command was accepted.
        """
        logger.info("Lights → warm white, brightness=%s", brightness)
        return self.set_color(255, 147, 41, brightness)

    def flash_red(self, brightness: int = 255) -> bool:
        """
        Enable a red flashing/breathing effect.
        Used at the peak of the alarm to get your attention.

        Returns True if the command was accepted.
        """
        payload: dict = {
            "on": True,
            "bri": max(1, min(255, brightness)),
            "seg": [
                {
                    "fx": 2,                # effect 2 = "Breathe" in WLED
                    "sx": 220,              # speed of the effect
                    "ix": 220,              # intensity of the effect
                    "col": [[255, 0, 0]],   # red
                },
            ],
        }
        logger.info("Lights → RED FLASH (alarm!)")
        return self._send(payload)

    def flash_yellow_once(
        self,
        brightness: int = 255,
        duration_seconds: float = 0.35,
        keep_on: bool = False,
    ) -> bool:
        """
        Show a short solid yellow confirmation pulse once.

        This is used to confirm that a voice session has exited.
        If *keep_on* is True the lights return to warm white instead
        of turning off, preserving the user's expectation that their
        light command should survive the session.

        Returns True if the commands were accepted by WLED.
        """
        logger.info("Lights → YELLOW FLASH (session exit, keep_on=%s)", keep_on)
        turned_yellow = self.set_color(255, 210, 0, brightness)
        time.sleep(max(0.05, duration_seconds))
        if keep_on:
            return turned_yellow and self.set_warm_white()
        return turned_yellow and self.turn_off()

    def turn_off(self) -> bool:
        """
        Turn all LEDs off.

        Returns True if the command was accepted.
        """
        logger.info("Lights → OFF")
        return self._send({"on": False})
