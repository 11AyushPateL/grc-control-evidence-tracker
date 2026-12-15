"""Framework definitions: controls, themes, and an optional cross-mapping."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_ID_RE = re.compile(r"^[A-Z]{1,3}\.\d+(\.\d+)*$")


class FrameworkError(ValueError):
    """Raised when a framework file is missing data or internally inconsistent."""


@dataclass(frozen=True, slots=True)
class Control:
    id: str
    title: str
    theme: str
    csf: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "title": self.title, "theme": self.theme, "csf": list(self.csf)}


@dataclass(frozen=True, slots=True)
class Framework:
    name: str
    version: str
    source: str
    mapping_status: str
    priority_themes: tuple[str, ...]
    themes: dict[str, str]
    controls: tuple[Control, ...]

    @property
    def control_index(self) -> dict[str, Control]:
        return {control.id: control for control in self.controls}

    def theme_label(self, theme: str) -> str:
        return self.themes.get(theme, theme)

    @classmethod
    def load(cls, path: str | Path) -> Framework:
        payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        return cls.from_mapping(payload)

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any]) -> Framework:
        raw_controls = payload.get("controls")
        if not isinstance(raw_controls, list) or not raw_controls:
            raise FrameworkError("framework must contain a non-empty 'controls' list")

        controls: list[Control] = []
        seen: set[str] = set()
        for index, raw in enumerate(raw_controls):
            if not isinstance(raw, dict):
                raise FrameworkError(f"control #{index} is not an object")
            control_id = str(raw.get("id", "")).strip()
            title = str(raw.get("title", "")).strip()
            theme = str(raw.get("theme", "")).strip()
            if not control_id or not title:
                raise FrameworkError(f"control #{index} is missing 'id' or 'title'")
            if not _ID_RE.match(control_id):
                raise FrameworkError(f"control id {control_id!r} does not look like A.8.15")
            if not theme:
                raise FrameworkError(f"control {control_id} is missing a theme")
            if control_id in seen:
                raise FrameworkError(f"duplicate control id {control_id}")
            seen.add(control_id)
            csf = raw.get("csf") or []
            if not isinstance(csf, list):
                raise FrameworkError(f"control {control_id} has a non-list 'csf' mapping")
            controls.append(
                Control(
                    id=control_id,
                    title=title,
                    theme=theme,
                    csf=tuple(str(item) for item in csf),
                )
            )

        themes = payload.get("themes") or {}
        if not isinstance(themes, dict):
            raise FrameworkError("'themes' must be an object mapping theme id to a label")

        priority = payload.get("priority_themes") or []
        if not isinstance(priority, list):
            raise FrameworkError("'priority_themes' must be a list")

        known_themes = {control.theme for control in controls}
        unknown = [theme for theme in priority if theme not in known_themes]
        if unknown:
            raise FrameworkError(f"priority_themes references unknown themes: {unknown}")

        return cls(
            name=str(payload.get("framework", "unnamed framework")),
            version=str(payload.get("version", "")),
            source=str(payload.get("source", "")),
            mapping_status=str(payload.get("mapping_status", "")),
            priority_themes=tuple(priority),
            themes={str(k): str(v) for k, v in themes.items()},
            controls=tuple(controls),
        )


def theme_order(framework: Framework) -> list[str]:
    """Themes in reporting order: explicit priority first, then the rest alphabetically."""
    ordered = list(framework.priority_themes)
    for theme in sorted({control.theme for control in framework.controls}):
        if theme not in ordered:
            ordered.append(theme)
    return ordered
