from __future__ import annotations

import json
from urllib import error as urlerror
from urllib import request as urlrequest

from config.settings import Settings
from core.logger import get_logger

logger = get_logger("ledfx")


class LedFxController:
    def __init__(self, settings: Settings) -> None:
        self.base_url = settings.ledfx_url.rstrip("/")
        self.preferred_virtual_id = settings.ledfx_virtual_id
        self.default_scene = settings.ledfx_default_scene
        self.default_effect = settings.ledfx_default_effect
        self._effect_cache: dict[str, tuple[str, str]] = {}

    @staticmethod
    def _normalize_name(name: str) -> str:
        return " ".join(name.lower().replace("_", " ").replace("-", " ").split())

    def _request(self, method: str, path: str, payload: dict | str | None = None) -> dict | list | None:
        data: bytes | None = None
        headers = {"Accept": "application/json"}

        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"

        req = urlrequest.Request(
            f"{self.base_url}{path}",
            data=data,
            headers=headers,
            method=method,
        )

        try:
            with urlrequest.urlopen(req, timeout=5) as response:
                body = response.read().decode("utf-8")
                if not body:
                    return {}
                return json.loads(body)
        except urlerror.URLError as err:
            logger.error("LedFx connection error: %s", err)
        except Exception as err:
            logger.error("LedFx request failed: %s", err)

        return None

    def get_virtuals(self) -> dict[str, dict]:
        payload = self._request("GET", "/api/virtuals")
        if not isinstance(payload, dict):
            return {}
        return payload.get("virtuals", {}) if payload.get("status") == "success" else {}

    def get_virtual(self, virtual_name_or_id: str | None = None) -> tuple[str, str, dict] | None:
        virtuals = self.get_virtuals()
        virtual = self.resolve_virtual_id(virtual_name_or_id)
        if virtual is None:
            return None

        virtual_id, virtual_name = virtual
        return virtual_id, virtual_name, virtuals.get(virtual_id, {})

    def get_scenes(self) -> dict[str, dict]:
        payload = self._request("GET", "/api/scenes")
        if not isinstance(payload, dict):
            return {}
        return payload.get("scenes", {}) if payload.get("status") == "success" else {}

    def get_effects(self, refresh: bool = False) -> dict[str, tuple[str, str]]:
        if self._effect_cache and not refresh:
            return self._effect_cache

        payload = self._request("GET", "/api/schema")
        if not isinstance(payload, dict):
            return self._effect_cache

        effects_payload = payload.get("effects")
        if not isinstance(effects_payload, dict):
            return self._effect_cache

        effects: dict[str, tuple[str, str]] = {}
        for effect_id, effect_data in effects_payload.items():
            if not isinstance(effect_data, dict):
                continue

            display_name = str(effect_data.get("name") or effect_id)
            effects[self._normalize_name(effect_id)] = (effect_id, display_name)
            effects[self._normalize_name(display_name)] = (effect_id, display_name)

        self._effect_cache = effects
        return self._effect_cache

    def resolve_virtual_id(self, requested_name_or_id: str | None = None) -> tuple[str, str] | None:
        virtuals = self.get_virtuals()
        if not virtuals:
            return None

        requested_candidates = [requested_name_or_id, self.preferred_virtual_id]
        for candidate in requested_candidates:
            if not candidate:
                continue

            normalized = self._normalize_name(candidate)
            if candidate in virtuals:
                name = virtuals[candidate].get("config", {}).get("name", candidate)
                return candidate, str(name)

            for virtual_id, virtual_data in virtuals.items():
                virtual_name = str(virtual_data.get("config", {}).get("name", virtual_id))
                if normalized == self._normalize_name(virtual_name):
                    return virtual_id, virtual_name

        for virtual_id, virtual_data in virtuals.items():
            if virtual_data.get("active"):
                virtual_name = str(virtual_data.get("config", {}).get("name", virtual_id))
                return virtual_id, virtual_name

        first_virtual_id = next(iter(virtuals))
        first_virtual = virtuals[first_virtual_id]
        first_name = str(first_virtual.get("config", {}).get("name", first_virtual_id))
        return first_virtual_id, first_name

    def resolve_scene(self, scene_name_or_id: str) -> tuple[str, str] | None:
        normalized = self._normalize_name(scene_name_or_id)
        scenes = self.get_scenes()
        if scene_name_or_id in scenes:
            return scene_name_or_id, str(scenes[scene_name_or_id].get("name", scene_name_or_id))

        for scene_id, scene_data in scenes.items():
            scene_name = str(scene_data.get("name", scene_id))
            scene_name_normalized = self._normalize_name(scene_name)
            if normalized == scene_name_normalized or normalized in scene_name_normalized:
                return scene_id, scene_name

        return None

    def resolve_effect(self, effect_name_or_id: str) -> tuple[str, str] | None:
        normalized = self._normalize_name(effect_name_or_id)
        effects = self.get_effects()
        if normalized in effects:
            return effects[normalized]

        for effect_name, effect in effects.items():
            if normalized in effect_name or effect_name in normalized:
                return effect

        return None

    def activate_virtual(self, virtual_name_or_id: str | None = None) -> str | None:
        virtual = self.resolve_virtual_id(virtual_name_or_id)
        if virtual is None:
            return None

        virtual_id, virtual_name = virtual
        payload = self._request("PUT", f"/api/virtuals/{virtual_id}", {"active": True})
        if isinstance(payload, dict) and payload.get("status") == "success":
            logger.info("LedFx virtual active → %s (%s)", virtual_name, virtual_id)
            return virtual_name
        return None

    def deactivate_virtual(self, virtual_name_or_id: str | None = None) -> str | None:
        virtual = self.resolve_virtual_id(virtual_name_or_id)
        if virtual is None:
            return None

        virtual_id, virtual_name = virtual
        payload = self._request("PUT", f"/api/virtuals/{virtual_id}", {"active": False})
        if isinstance(payload, dict) and payload.get("status") == "success":
            logger.info("LedFx virtual inactive → %s (%s)", virtual_name, virtual_id)
            return virtual_name
        return None

    def activate_scene(self, scene_name_or_id: str | None = None) -> str | None:
        requested_scene = scene_name_or_id or self.default_scene
        if not requested_scene:
            return None

        scene = self.resolve_scene(requested_scene)
        if scene is None:
            logger.error("Unknown LedFx scene: %s", requested_scene)
            return None

        scene_id, scene_name = scene
        payload = self._request("PUT", "/api/scenes", {"id": scene_id, "action": "activate"})
        if isinstance(payload, dict) and payload.get("status") == "success":
            logger.info("LedFx scene active → %s (%s)", scene_name, scene_id)
            return scene_name
        return None

    def deactivate_scene(self, scene_name_or_id: str | None = None) -> str | None:
        requested_scene = scene_name_or_id or self.default_scene
        if not requested_scene:
            return None

        scene = self.resolve_scene(requested_scene)
        if scene is None:
            logger.error("Unknown LedFx scene: %s", requested_scene)
            return None

        scene_id, scene_name = scene
        payload = self._request("PUT", "/api/scenes", {"id": scene_id, "action": "deactivate"})
        if isinstance(payload, dict) and payload.get("status") == "success":
            logger.info("LedFx scene inactive → %s (%s)", scene_name, scene_id)
            return scene_name
        return None

    def set_effect(
        self,
        effect_name_or_id: str | None = None,
        *,
        virtual_name_or_id: str | None = None,
        config: dict | None = None,
    ) -> str | None:
        requested_effect = effect_name_or_id or self.default_effect
        if not requested_effect:
            return None

        virtual = self.resolve_virtual_id(virtual_name_or_id)
        if virtual is None:
            return None

        effect = self.resolve_effect(requested_effect)
        if effect is None:
            logger.error("Unknown LedFx effect: %s", requested_effect)
            return None

        virtual_id, virtual_name = virtual
        effect_id, effect_name = effect
        self.activate_virtual(virtual_id)
        payload = self._request(
            "POST",
            f"/api/virtuals/{virtual_id}/effects",
            {"type": effect_id, "config": config or {}},
        )
        if isinstance(payload, dict) and payload.get("status") == "success":
            logger.info(
                "LedFx effect → %s (%s) on %s (%s)",
                effect_name,
                effect_id,
                virtual_name,
                virtual_id,
            )
            return effect_name
        return None

    def activate_default(self) -> tuple[str, str] | None:
        if self.default_scene:
            scene_name = self.activate_scene(self.default_scene)
            if scene_name:
                return "scene", scene_name

        if self.default_effect:
            effect_name = self.set_effect(self.default_effect)
            if effect_name:
                return "effect", effect_name

        virtual = self.get_virtual()
        if virtual is not None:
            virtual_id, _, virtual_data = virtual
            active_effect = virtual_data.get("effect") or {}
            if isinstance(active_effect, dict):
                active_effect_type = active_effect.get("type")
                active_effect_name = self.set_effect(active_effect_type, virtual_name_or_id=virtual_id) if active_effect_type else None
                if active_effect_name:
                    return "effect", active_effect_name

            last_effect = virtual_data.get("last_effect")
            if isinstance(last_effect, str):
                last_effect_name = self.set_effect(last_effect, virtual_name_or_id=virtual_id)
                if last_effect_name:
                    return "effect", last_effect_name

        fallback_effect_name = self.set_effect("fade")
        if fallback_effect_name:
            return "effect", fallback_effect_name

        virtual_name = self.activate_virtual()
        if virtual_name:
            return "virtual", virtual_name

        return None