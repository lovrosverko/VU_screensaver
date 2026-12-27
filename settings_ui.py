#!/usr/bin/env python3
"""GTK3 Settings GUI for VU Screensaver with instant auto-save and Holiday Mode."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_PKGS_DIR = Path(__file__).resolve().parent / ".pkgs"
if _PKGS_DIR.is_dir() and str(_PKGS_DIR) not in sys.path:
    sys.path.insert(0, str(_PKGS_DIR))

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

from config import ScreensaverConfig, load_config, save_config
from visualizer import HOLIDAY_MODE_NAMES, HOLIDAY_PALETTES, MODE_NAMES, PALETTES

PROJECT_DIR = Path(__file__).resolve().parent


class SettingsWindow(Gtk.Window):
    def __init__(self) -> None:
        super().__init__(title="VU Screensaver — Postavke")
        self.set_border_width(16)
        self.set_default_size(860, 380)
        self.set_resizable(True)

        settings = Gtk.Settings.get_default()
        if settings is not None:
            settings.set_property("gtk-application-prefer-dark-theme", True)

        self._loading = True
        self.cfg = load_config()

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.add(vbox)

        # Landscape two-column layout
        cols_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
        vbox.pack_start(cols_box, True, True, 0)

        left_grid = Gtk.Grid(column_spacing=14, row_spacing=10)
        right_grid = Gtk.Grid(column_spacing=14, row_spacing=10)
        cols_box.pack_start(left_grid, True, True, 0)
        cols_box.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)
        cols_box.pack_start(right_grid, True, True, 0)

        # --- Left Column: Behaviour & Timing ---
        l_row = 0

        self.sw_enabled = Gtk.Switch()
        self.sw_enabled.set_active(self.cfg.enabled)
        self.sw_enabled.set_halign(Gtk.Align.END)
        self.sw_enabled.connect("notify::active", self._on_setting_changed)
        left_grid.attach(self._label("Automatsko pokretanje (idle watcher)"), 0, l_row, 1, 1)
        left_grid.attach(self.sw_enabled, 1, l_row, 1, 1)
        l_row += 1

        self.sw_holiday = Gtk.Switch()
        self.sw_holiday.set_active(self.cfg.holiday_mode)
        self.sw_holiday.set_halign(Gtk.Align.END)
        self.sw_holiday.connect("notify::active", self._on_holiday_toggled)
        left_grid.attach(self._label("Blagdanski način (Božić / Nova godina)"), 0, l_row, 1, 1)
        left_grid.attach(self.sw_holiday, 1, l_row, 1, 1)
        l_row += 1

        self.sp_idle = Gtk.SpinButton.new_with_range(10, 3600, 10)
        self.sp_idle.set_value(self.cfg.idle_seconds)
        self.sp_idle.connect("value-changed", self._on_setting_changed)
        left_grid.attach(self._label("Vrijeme do pokretanja (sekunde)"), 0, l_row, 1, 1)
        left_grid.attach(self.sp_idle, 1, l_row, 1, 1)
        l_row += 1

        self.sp_cycle = Gtk.SpinButton.new_with_range(10, 3600, 10)
        self.sp_cycle.set_value(self.cfg.cycle_seconds)
        self.sp_cycle.connect("value-changed", self._on_setting_changed)
        left_grid.attach(self._label("Vrijeme rotiranja preseta (sekunde)"), 0, l_row, 1, 1)
        left_grid.attach(self.sp_cycle, 1, l_row, 1, 1)
        l_row += 1

        self.sw_auto_cycle = Gtk.Switch()
        self.sw_auto_cycle.set_active(self.cfg.auto_cycle)
        self.sw_auto_cycle.set_halign(Gtk.Align.END)
        self.sw_auto_cycle.connect("notify::active", self._on_setting_changed)
        left_grid.attach(self._label("Automatska promjena preseta"), 0, l_row, 1, 1)
        left_grid.attach(self.sw_auto_cycle, 1, l_row, 1, 1)
        l_row += 1

        self.sw_random_cycle = Gtk.Switch()
        self.sw_random_cycle.set_active(self.cfg.random_cycle)
        self.sw_random_cycle.set_halign(Gtk.Align.END)
        self.sw_random_cycle.connect("notify::active", self._on_setting_changed)
        left_grid.attach(self._label("Nasumičan redoslijed preseta"), 0, l_row, 1, 1)
        left_grid.attach(self.sw_random_cycle, 1, l_row, 1, 1)
        l_row += 1

        self.sw_inhibit_video = Gtk.Switch()
        self.sw_inhibit_video.set_active(self.cfg.inhibit_on_video)
        self.sw_inhibit_video.set_halign(Gtk.Align.END)
        self.sw_inhibit_video.connect("notify::active", self._on_setting_changed)
        left_grid.attach(self._label("Pauziraj dok gledam film / fullscreen"), 0, l_row, 1, 1)
        left_grid.attach(self.sw_inhibit_video, 1, l_row, 1, 1)

        # --- Right Column: Visuals & Audio ---
        r_row = 0

        self.cb_mode = Gtk.ComboBoxText()
        self.cb_mode.connect("changed", self._on_setting_changed)
        right_grid.attach(self._label("Početni preset"), 0, r_row, 1, 1)
        right_grid.attach(self.cb_mode, 1, r_row, 1, 1)
        r_row += 1

        self.cb_palette = Gtk.ComboBoxText()
        self.cb_palette.connect("changed", self._on_setting_changed)
        right_grid.attach(self._label("Paleta boja"), 0, r_row, 1, 1)
        right_grid.attach(self.cb_palette, 1, r_row, 1, 1)
        r_row += 1

        self._populate_mode_and_palette_combos(
            self.cfg.holiday_mode, self.cfg.default_mode, self.cfg.default_palette
        )

        self.sc_brightness = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0.15, 2.00, 0.05
        )
        self.sc_brightness.set_value(self.cfg.max_brightness)
        self.sc_brightness.set_hexpand(True)
        self.sc_brightness.connect("value-changed", self._on_setting_changed)
        right_grid.attach(self._label("Maksimalna svjetlina"), 0, r_row, 1, 1)
        right_grid.attach(self.sc_brightness, 1, r_row, 1, 1)
        r_row += 1

        self.sc_pulse = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0.0, 2.0, 0.05
        )
        self.sc_pulse.set_value(self.cfg.pulse_strength)
        self.sc_pulse.set_hexpand(True)
        self.sc_pulse.connect("value-changed", self._on_setting_changed)
        right_grid.attach(self._label("Pulsiranje svjetline (bas/glasnoća)"), 0, r_row, 1, 1)
        right_grid.attach(self.sc_pulse, 1, r_row, 1, 1)
        r_row += 1

        self.sc_binary_speed = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0.2, 2.5, 0.05
        )
        self.sc_binary_speed.set_value(self.cfg.binary_speed)
        self.sc_binary_speed.set_hexpand(True)
        self.sc_binary_speed.connect("value-changed", self._on_setting_changed)
        right_grid.attach(self._label("Brzina binarnih čestica"), 0, r_row, 1, 1)
        right_grid.attach(self.sc_binary_speed, 1, r_row, 1, 1)
        r_row += 1

        self.sw_track_info = Gtk.Switch()
        self.sw_track_info.set_active(self.cfg.show_track_info)
        self.sw_track_info.set_halign(Gtk.Align.END)
        self.sw_track_info.connect("notify::active", self._on_setting_changed)
        right_grid.attach(self._label("Prikaži izvođača i naziv pjesme"), 0, r_row, 1, 1)
        right_grid.attach(self.sw_track_info, 1, r_row, 1, 1)

        # Bottom bar: status + action buttons
        bottom_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        vbox.pack_end(bottom_box, False, False, 0)

        self.status_label = Gtk.Label(label="Promjene se spremaju automatski.")
        self.status_label.set_halign(Gtk.Align.START)
        bottom_box.pack_start(self.status_label, True, True, 0)

        btn_test = Gtk.Button(label="Testiraj u prozoru")
        btn_test.connect("clicked", self._on_test_windowed)
        bottom_box.pack_start(btn_test, False, False, 0)

        btn_run = Gtk.Button(label="Pokreni Fullscreen")
        btn_run.connect("clicked", self._on_run_fullscreen)
        bottom_box.pack_start(btn_run, False, False, 0)

        btn_close = Gtk.Button(label="Zatvori")
        btn_close.connect("clicked", lambda *_: self.close())
        bottom_box.pack_start(btn_close, False, False, 0)

        self._loading = False

    @staticmethod
    def _label(text: str) -> Gtk.Label:
        lbl = Gtk.Label(label=text)
        lbl.set_xalign(0.0)
        return lbl

    def _populate_mode_and_palette_combos(
        self, holiday: bool, selected_mode: int, selected_palette: int
    ) -> None:
        modes = HOLIDAY_MODE_NAMES if holiday else MODE_NAMES
        palettes = HOLIDAY_PALETTES if holiday else PALETTES

        self.cb_mode.remove_all()
        self.cb_mode.append_text("Nasumično")
        for idx, name in enumerate(modes, start=1):
            self.cb_mode.append_text(f"{idx}. {name}")
        self.cb_mode.set_active(
            selected_mode if 0 <= selected_mode <= len(modes) else 0
        )

        self.cb_palette.remove_all()
        self.cb_palette.append_text("Nasumično")
        for name, *_ in palettes:
            self.cb_palette.append_text(name)
        self.cb_palette.set_active(
            selected_palette if 0 <= selected_palette <= len(palettes) else 0
        )

    def _gather_and_save(self) -> ScreensaverConfig:
        cfg = ScreensaverConfig(
            enabled=self.sw_enabled.get_active(),
            idle_seconds=int(self.sp_idle.get_value()),
            cycle_seconds=int(self.sp_cycle.get_value()),
            auto_cycle=self.sw_auto_cycle.get_active(),
            random_cycle=self.sw_random_cycle.get_active(),
            default_mode=max(0, self.cb_mode.get_active()),
            default_palette=max(0, self.cb_palette.get_active()),
            max_brightness=round(float(self.sc_brightness.get_value()), 2),
            pulse_strength=round(float(self.sc_pulse.get_value()), 2),
            binary_speed=round(float(self.sc_binary_speed.get_value()), 2),
            show_track_info=self.sw_track_info.get_active(),
            holiday_mode=self.sw_holiday.get_active(),
            inhibit_on_video=self.sw_inhibit_video.get_active(),
        )
        save_config(cfg)
        self.cfg = cfg

        if cfg.enabled:
            res = subprocess.run(
                ["pgrep", "-f", str(PROJECT_DIR / "idle_watcher.py")],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if res.returncode != 0:
                subprocess.Popen(
                    [sys.executable, str(PROJECT_DIR / "idle_watcher.py")],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
        return cfg

    def _on_holiday_toggled(self, *_args: object) -> None:
        if self._loading:
            return
        self._loading = True
        self._populate_mode_and_palette_combos(self.sw_holiday.get_active(), 0, 0)
        self._loading = False
        self._on_setting_changed()

    def _on_setting_changed(self, *_args: object) -> None:
        if self._loading:
            return
        self._gather_and_save()
        self.status_label.set_text("Postavke automatski spremljene.")

    def _on_test_windowed(self, _widget: Gtk.Widget) -> None:
        self._gather_and_save()
        subprocess.Popen(
            [sys.executable, str(PROJECT_DIR / "main.py"), "--windowed"],
            start_new_session=True,
        )

    def _on_run_fullscreen(self, _widget: Gtk.Widget) -> None:
        self._gather_and_save()
        subprocess.Popen(
            [sys.executable, str(PROJECT_DIR / "main.py"), "--screensaver"],
            start_new_session=True,
        )


def main() -> int:
    win = SettingsWindow()
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    Gtk.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
