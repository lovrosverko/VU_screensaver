"""Shared configuration management for VU Screensaver."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parent / "config.json"


@dataclass
class ScreensaverConfig:
    enabled: bool = True
    idle_seconds: int = 120
    cycle_seconds: int = 120
    auto_cycle: bool = True
    random_cycle: bool = True
    default_mode: int = 0  # 0 = Random, 1..N = specific preset
    default_palette: int = 0  # 0 = Random, 1..N = specific palette
    max_brightness: float = 0.55
    pulse_strength: float = 1.0
    binary_speed: float = 1.0
    show_track_info: bool = True
    holiday_mode: bool = False
    inhibit_on_video: bool = True


def load_config() -> ScreensaverConfig:
    if not CONFIG_PATH.is_file():
        return ScreensaverConfig()
    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        defaults = asdict(ScreensaverConfig())
        merged = {k: raw.get(k, v) for k, v in defaults.items()}
        return ScreensaverConfig(**merged)
    except Exception:
        return ScreensaverConfig()


def save_config(cfg: ScreensaverConfig) -> None:
    CONFIG_PATH.write_text(
        json.dumps(asdict(cfg), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
