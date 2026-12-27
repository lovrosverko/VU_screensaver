"""MPRIS2 D-Bus listener for currently playing track (Spotify, radio streams, etc.)."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from gi.repository import Gio, GLib


@dataclass
class TrackInfo:
    artist: str = ""
    title: str = ""
    player: str = ""

    @property
    def is_valid(self) -> bool:
        return bool(self.artist or self.title)


class NowPlayingMonitor:
    """Polls MPRIS2 media players on Session D-Bus in a background thread."""

    def __init__(self, poll_interval: float = 2.0) -> None:
        self.poll_interval = poll_interval
        self._lock = threading.Lock()
        self._running = False
        self._thread: threading.Thread | None = None
        self._track = TrackInfo()

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=1.5)
            self._thread = None

    def get_track(self) -> TrackInfo:
        with self._lock:
            return TrackInfo(
                artist=self._track.artist,
                title=self._track.title,
                player=self._track.player,
            )

    def _run_loop(self) -> None:
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except Exception:
            return

        while self._running:
            info = self._query_active_player(bus)
            with self._lock:
                self._track = info
            time.sleep(self.poll_interval)

    @staticmethod
    def _query_active_player(bus: Gio.DBusConnection) -> TrackInfo:
        try:
            res = bus.call_sync(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "ListNames",
                None,
                GLib.VariantType("(as)"),
                Gio.DBusCallFlags.NONE,
                1000,
                None,
            )
            names = [n for n in res.unpack()[0] if n.startswith("org.mpris.MediaPlayer2.")]
        except Exception:
            return TrackInfo()

        # Prefer Spotify or dedicated audio players if multiple are Playing
        names.sort(key=lambda n: (0 if "spotify" in n.lower() else 1, n))

        for name in names:
            try:
                props_res = bus.call_sync(
                    name,
                    "/org/mpris/MediaPlayer2",
                    "org.freedesktop.DBus.Properties",
                    "GetAll",
                    GLib.Variant("(s)", ("org.mpris.MediaPlayer2.Player",)),
                    GLib.VariantType("(a{sv})"),
                    Gio.DBusCallFlags.NONE,
                    800,
                    None,
                )
                props = props_res.unpack()[0]
            except Exception:
                continue

            status = props.get("PlaybackStatus", "")
            if status != "Playing":
                continue

            meta = props.get("Metadata", {})
            raw_artist = meta.get("xesam:artist", [])
            if isinstance(raw_artist, (list, tuple)):
                artist = ", ".join(str(a).strip() for a in raw_artist if str(a).strip())
            else:
                artist = str(raw_artist).strip()

            title = str(meta.get("xesam:title", "")).strip()

            # Many radio streams put "Artist - Song" inside xesam:title with empty artist
            if not artist and " - " in title:
                parts = title.split(" - ", 1)
                artist = parts[0].strip()
                title = parts[1].strip()

            if artist or title:
                player_label = name.replace("org.mpris.MediaPlayer2.", "").split(".")[0]
                return TrackInfo(artist=artist, title=title, player=player_label)

        return TrackInfo()
