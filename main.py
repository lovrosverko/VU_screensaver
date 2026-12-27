#!/usr/bin/env python3
"""VU Screensaver — Audio-reactive mathematical curve screensaver for X11."""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

# Allow running directly with system python3 using local .pkgs directory
_PKGS_DIR = Path(__file__).resolve().parent / ".pkgs"
if _PKGS_DIR.is_dir() and str(_PKGS_DIR) not in sys.path:
    sys.path.insert(0, str(_PKGS_DIR))

import moderngl
import pygame

from audio import AudioAnalyzer
from config import load_config
from now_playing import NowPlayingMonitor
from visualizer import HOLIDAY_MODE_NAMES, MODE_NAMES, MathVisualizer


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audio-reactive mathematical screensaver")
    parser.add_argument(
        "--windowed",
        action="store_true",
        help="Run in a 1280x720 window instead of fullscreen",
    )
    parser.add_argument(
        "--screensaver",
        action="store_true",
        help="Strict screensaver mode: exit on any key press, click, or mouse movement",
    )
    parser.add_argument(
        "--mode",
        type=int,
        default=None,
        choices=range(1, len(MODE_NAMES) + 1),
        help=f"Initial mathematical curve mode (1-{len(MODE_NAMES)}, default: random)",
    )
    parser.add_argument(
        "--cycle-seconds",
        type=float,
        default=None,
        help="Seconds between scene changes (overrides config)",
    )
    parser.add_argument(
        "--max-brightness",
        type=float,
        default=None,
        help="Maximum screen luminance cap (0.15 - 2.00, overrides config)",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Use synthetic audio instead of system loopback",
    )
    parser.add_argument(
        "--holiday",
        action="store_true",
        help="Enable Christmas / New Year holiday presets",
    )
    parser.add_argument(
        "--window-id",
        type=str,
        default=os.environ.get("XSCREENSAVER_WINDOW", ""),
        help="Optional X11 Window ID (used by xscreensaver)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    cfg = load_config()

    if args.window_id:
        os.environ["SDL_WINDOWID"] = args.window_id

    # Prevent Pygame/SDL from opening an audio playback stream on PulseAudio/PipeWire
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    pygame.display.init()
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MAJOR_VERSION, 3)
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MINOR_VERSION, 3)
    pygame.display.gl_set_attribute(
        pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_CORE
    )
    pygame.display.gl_set_attribute(pygame.GL_DOUBLEBUFFER, 1)

    flags = pygame.OPENGL | pygame.DOUBLEBUF
    if args.windowed and not args.window_id:
        width, height = 1280, 720
        flags |= pygame.RESIZABLE
    elif not args.window_id:
        info = pygame.display.Info()
        width, height = info.current_w or 1920, info.current_h or 1080
        flags |= pygame.FULLSCREEN | pygame.NOFRAME
    else:
        width, height = 1280, 720

    pygame.display.set_mode((width, height), flags)
    pygame.display.set_caption("VU Screensaver")

    if not args.windowed:
        pygame.mouse.set_visible(False)

    holiday_mode = args.holiday or cfg.holiday_mode
    active_modes = HOLIDAY_MODE_NAMES if holiday_mode else MODE_NAMES

    init_mode = (
        (args.mode - 1)
        if args.mode is not None
        else ((cfg.default_mode - 1) if 0 < cfg.default_mode <= len(active_modes) else None)
    )
    init_palette = (cfg.default_palette - 1) if cfg.default_palette > 0 else None
    max_brightness = (
        args.max_brightness if args.max_brightness is not None else cfg.max_brightness
    )
    cycle_seconds = (
        args.cycle_seconds if args.cycle_seconds is not None else float(cfg.cycle_seconds)
    )

    ctx = moderngl.create_context()
    visualizer = MathVisualizer(
        ctx=ctx,
        width=width,
        height=height,
        max_brightness=max_brightness,
        initial_mode=init_mode,
        initial_palette=init_palette,
        cycle_interval=cycle_seconds,
        auto_cycle=cfg.auto_cycle,
        random_cycle=cfg.random_cycle,
        pulse_strength=cfg.pulse_strength,
        binary_speed=cfg.binary_speed,
        holiday_mode=holiday_mode,
    )

    analyzer = AudioAnalyzer(force_demo=args.demo)
    analyzer.start()

    show_track_info = cfg.show_track_info
    now_playing = NowPlayingMonitor()
    if show_track_info:
        now_playing.start()

    clock = pygame.time.Clock()
    start_time = time.monotonic()
    last_time = start_time
    initial_mouse_pos = pygame.mouse.get_pos()

    running = True
    try:
        while running:
            now = time.monotonic()
            dt = min(now - last_time, 0.05)
            last_time = now

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.VIDEORESIZE:
                    visualizer.resize(event.w, event.h)
                elif args.screensaver and (now - start_time > 0.6):
                    if event.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN):
                        running = False
                    elif event.type == pygame.MOUSEMOTION:
                        mx, my = event.pos
                        dx = mx - initial_mouse_pos[0]
                        dy = my - initial_mouse_pos[1]
                        if dx * dx + dy * dy > 144:  # > 12px movement
                            running = False
                elif event.type == pygame.KEYDOWN:
                    if event.key in (pygame.K_ESCAPE, pygame.K_q):
                        running = False
                    elif event.key == pygame.K_SPACE:
                        mode_name = visualizer.next_mode()
                        print(f"[Mode] {mode_name}")
                    elif event.key == pygame.K_c:
                        pal_name = visualizer.next_palette()
                        print(f"[Palette] {pal_name}")
                    elif event.key == pygame.K_UP:
                        b = visualizer.adjust_brightness(0.04)
                        print(f"[Brightness Cap] {b:.2f}")
                    elif event.key == pygame.K_DOWN:
                        b = visualizer.adjust_brightness(-0.04)
                        print(f"[Brightness Cap] {b:.2f}")
                    elif event.key == pygame.K_a:
                        visualizer.auto_cycle = not visualizer.auto_cycle
                        print(f"[Auto Cycle] {'ON' if visualizer.auto_cycle else 'OFF'}")
                    elif event.key == pygame.K_n:
                        show_track_info = not show_track_info
                        if show_track_info:
                            now_playing.start()
                        print(f"[Track Info] {'ON' if show_track_info else 'OFF'}")
                    elif pygame.K_1 <= event.key <= pygame.K_9:
                        idx = event.key - pygame.K_1
                        if idx < len(active_modes):
                            visualizer.mode = idx
                            print(f"[Mode] {active_modes[visualizer.mode]}")
                    elif event.key == pygame.K_0 and len(active_modes) >= 10:
                        visualizer.mode = 9
                        print(f"[Mode] {active_modes[visualizer.mode]}")

            features = analyzer.get_features()
            track = now_playing.get_track() if show_track_info else None
            visualizer.render(features, dt, track=track)
            pygame.display.flip()
            clock.tick(60)
    finally:
        now_playing.stop()
        analyzer.stop()
        pygame.quit()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
