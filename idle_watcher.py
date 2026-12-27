#!/usr/bin/env python3
"""Lightweight X11 idle watcher that launches VU Screensaver after N seconds."""

from __future__ import annotations

import argparse
import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path

from gi.repository import Gio, GLib

from config import load_config


def is_dbus_idle_inhibited() -> bool:
    """Check if GNOME SessionManager has an active idle inhibitor (e.g. VLC, mpv, browser video)."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        res = bus.call_sync(
            "org.gnome.SessionManager",
            "/org/gnome/SessionManager",
            "org.gnome.SessionManager",
            "IsInhibited",
            GLib.Variant("(u)", (8,)),  # 8 = inhibit idle
            GLib.VariantType("(b)"),
            Gio.DBusCallFlags.NONE,
            500,
            None,
        )
        return bool(res.unpack()[0])
    except Exception:
        return False


def is_active_window_fullscreen() -> bool:
    """Check if the currently focused X11 window is in fullscreen mode."""
    try:
        root_out = subprocess.check_output(
            ["xprop", "-root", "_NET_ACTIVE_WINDOW"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=1.0,
        )
        if "0x0" in root_out or "#" not in root_out:
            return False
        win_id = root_out.split("#", 1)[1].strip().split()[0]
        state_out = subprocess.check_output(
            ["xprop", "-id", win_id, "_NET_WM_STATE"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=1.0,
        )
        return "_NET_WM_STATE_FULLSCREEN" in state_out
    except Exception:
        return False


def is_watching_movie() -> bool:
    """Return True if a video player / browser video is inhibiting idle or active window is fullscreen."""
    return is_dbus_idle_inhibited() or is_active_window_fullscreen()


class _XScreenSaverInfo(ctypes.Structure):
    _fields_ = [
        ("window", ctypes.c_ulong),
        ("state", ctypes.c_int),
        ("kind", ctypes.c_int),
        ("til_or_since", ctypes.c_ulong),
        ("idle", ctypes.c_ulong),
        ("event_mask", ctypes.c_ulong),
    ]


class X11IdleMonitor:
    """Queries X11 idle time in milliseconds via libX11 + libXss."""

    def __init__(self) -> None:
        self._x11 = ctypes.cdll.LoadLibrary("libX11.so.6")
        self._xss = ctypes.cdll.LoadLibrary("libXss.so.1")

        self._x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self._x11.XOpenDisplay.restype = ctypes.c_void_p
        self._x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        self._x11.XDefaultRootWindow.restype = ctypes.c_ulong
        self._x11.XCloseDisplay.argtypes = [ctypes.c_void_p]

        self._xss.XScreenSaverAllocInfo.restype = ctypes.POINTER(_XScreenSaverInfo)
        self._xss.XScreenSaverQueryInfo.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.POINTER(_XScreenSaverInfo),
        ]
        self._xss.XScreenSaverQueryInfo.restype = ctypes.c_int
        self._x11.XFree.argtypes = [ctypes.c_void_p]

        self._dpy = self._x11.XOpenDisplay(None)
        if not self._dpy:
            raise RuntimeError("Cannot open X11 display (DISPLAY not set?)")
        self._root = self._x11.XDefaultRootWindow(self._dpy)
        self._info = self._xss.XScreenSaverAllocInfo()

    def get_idle_seconds(self) -> float:
        self._xss.XScreenSaverQueryInfo(self._dpy, self._root, self._info)
        return self._info.contents.idle / 1000.0

    def close(self) -> None:
        if self._info:
            self._x11.XFree(self._info)
            self._info = None
        if self._dpy:
            self._x11.XCloseDisplay(self._dpy)
            self._dpy = None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="X11 idle watcher for VU Screensaver")
    parser.add_argument(
        "--idle-seconds",
        type=float,
        default=120.0,
        help="Idle seconds before launching screensaver (default: 120)",
    )
    parser.add_argument(
        "--cycle-seconds",
        type=float,
        default=120.0,
        help="Seconds between random scene changes (default: 120)",
    )
    parser.add_argument(
        "--poll-seconds",
        type=float,
        default=2.0,
        help="Polling interval in seconds (default: 2.0)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    main_script = Path(__file__).resolve().parent / "main.py"

    monitor = X11IdleMonitor()
    print(
        f"[VU Watcher] Active. Launching screensaver after {args.idle_seconds:.0f}s idle "
        f"(scene change every {args.cycle_seconds:.0f}s)."
    )

    try:
        while True:
            cfg = load_config()
            if not cfg.enabled:
                time.sleep(args.poll_seconds)
                continue

            idle_limit = float(cfg.idle_seconds) if cfg.idle_seconds > 0 else args.idle_seconds
            idle = monitor.get_idle_seconds()
            if idle >= idle_limit:
                if cfg.inhibit_on_video and is_watching_movie():
                    time.sleep(args.poll_seconds)
                    continue
                subprocess.run(
                    [
                        sys.executable,
                        str(main_script),
                        "--screensaver",
                    ],
                    env=os.environ.copy(),
                )
                # Brief cooldown after user wakes the screen
                time.sleep(max(args.poll_seconds, 3.0))
            else:
                time.sleep(args.poll_seconds)
    except KeyboardInterrupt:
        pass
    finally:
        monitor.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
