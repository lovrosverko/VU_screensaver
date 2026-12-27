"""Audio loopback capture and FFT analyzer for VU_screensaver."""

from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass, field

import numpy as np


@dataclass
class AudioFeatures:
    """Smoothed audio-reactive features in the [0.0, 1.0] range."""

    bass: float = 0.0
    low_mid: float = 0.0
    mid: float = 0.0
    high: float = 0.0
    energy: float = 0.0
    beat: float = 0.0
    spectrum: np.ndarray = field(default_factory=lambda: np.zeros(64, dtype=np.float32))
    active: bool = False
    source_name: str = "Demo (Silent)"


class AudioAnalyzer:
    """Captures system audio via PulseAudio/PipeWire loopback and computes FFT bands."""

    def __init__(
        self,
        sample_rate: int = 48000,
        block_size: int = 1024,
        num_bins: int = 64,
        force_demo: bool = False,
    ) -> None:
        self.sample_rate = sample_rate
        self.block_size = block_size
        self.num_bins = num_bins
        self.force_demo = force_demo

        self._lock = threading.Lock()
        self._running = False
        self._thread: threading.Thread | None = None

        self._features = AudioFeatures(spectrum=np.zeros(num_bins, dtype=np.float32))
        self._window = np.hanning(block_size).astype(np.float32)

        # Precompute logarithmic frequency bin edges from 25 Hz to 14000 Hz
        freqs = np.fft.rfftfreq(block_size, d=1.0 / sample_rate)
        self._freqs = freqs
        self._bin_masks = self._build_log_bin_masks(freqs, num_bins, 25.0, 14000.0)

        # Band masks
        self._bass_mask = (freqs >= 20.0) & (freqs < 140.0)
        self._low_mid_mask = (freqs >= 140.0) & (freqs < 500.0)
        self._mid_mask = (freqs >= 500.0) & (freqs < 2000.0)
        self._high_mask = (freqs >= 2000.0) & (freqs <= 10000.0)

        # Auto-gain and beat detection state
        self._agc_peak = 0.05
        self._bass_history = 0.0
        self._beat_val = 0.0
        self._last_audio_time = 0.0

    @staticmethod
    def _build_log_bin_masks(
        freqs: np.ndarray, num_bins: int, f_min: float, f_max: float
    ) -> list[np.ndarray]:
        edges = np.geomspace(f_min, f_max, num_bins + 1)
        masks: list[np.ndarray] = []
        for i in range(num_bins):
            mask = (freqs >= edges[i]) & (freqs < edges[i + 1])
            if not np.any(mask):
                idx = int(np.argmin(np.abs(freqs - 0.5 * (edges[i] + edges[i + 1]))))
                mask = np.zeros_like(freqs, dtype=bool)
                mask[idx] = True
            masks.append(mask)
        return masks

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

    def get_features(self) -> AudioFeatures:
        with self._lock:
            return AudioFeatures(
                bass=self._features.bass,
                low_mid=self._features.low_mid,
                mid=self._features.mid,
                high=self._features.high,
                energy=self._features.energy,
                beat=self._features.beat,
                spectrum=self._features.spectrum.copy(),
                active=self._features.active,
                source_name=self._features.source_name,
            )

    @staticmethod
    def _find_loopback_mic():
        try:
            import soundcard as sc

            default_spk = sc.default_speaker()
            if default_spk is not None:
                mics = sc.all_microphones(include_loopback=True)
                for mic in mics:
                    if mic.isloopback and default_spk.name in mic.name:
                        return mic
                for mic in mics:
                    if mic.isloopback:
                        return mic
        except Exception:
            pass
        return None

    def _run_loop(self) -> None:
        if not self.force_demo:
            mic = self._find_loopback_mic()
            if mic is not None:
                try:
                    # Leave blocksize=None so PulseAudio/PipeWire keeps its default
                    # server buffer and does not force low-latency graph reconfigs.
                    with mic.recorder(samplerate=self.sample_rate) as rec:
                        while self._running:
                            data = rec.record(numframes=self.block_size)
                            self._process_chunk(data, mic.name)
                    return
                except Exception as exc:
                    print(f"[Audio] Loopback error ({exc}), switching to idle/demo mode.")

        # Fallback idle/demo loop
        t0 = time.monotonic()
        while self._running:
            self._process_demo(time.monotonic() - t0)
            time.sleep(1.0 / 60.0)

    def _smooth(self, prev: float, target: float, attack: float = 0.45, decay: float = 0.10) -> float:
        alpha = attack if target > prev else decay
        return prev + alpha * (target - prev)

    def _process_chunk(self, data: np.ndarray, source_name: str) -> None:
        if data.ndim > 1:
            mono = np.mean(data, axis=1, dtype=np.float32)
        else:
            mono = data.astype(np.float32, copy=False)

        if len(mono) < self.block_size:
            mono = np.pad(mono, (0, self.block_size - len(mono)))
        elif len(mono) > self.block_size:
            mono = mono[: self.block_size]

        rms = float(np.sqrt(np.mean(mono * mono)))
        now = time.monotonic()

        # If completely silent for > 2.5 seconds, blend into gentle idle breathing
        if rms > 1e-4:
            self._last_audio_time = now
        elif now - self._last_audio_time > 2.5:
            self._process_demo(now, source_name=f"{source_name} (idle)")
            return

        # Auto-gain control
        self._agc_peak = max(rms, self._agc_peak * 0.995, 0.015)
        norm_mono = mono / (self._agc_peak * 2.5)

        fft_mag = np.abs(np.fft.rfft(norm_mono * self._window)) / (self.block_size * 0.25)
        fft_mag = np.log1p(fft_mag * 3.0) / math.log1p(6.0)

        def band_val(mask: np.ndarray) -> float:
            if not np.any(mask):
                return 0.0
            return float(np.clip(np.mean(fft_mag[mask]) * 1.4, 0.0, 1.0))

        raw_bass = band_val(self._bass_mask)
        raw_low_mid = band_val(self._low_mid_mask)
        raw_mid = band_val(self._mid_mask)
        raw_high = band_val(self._high_mask)
        raw_energy = float(np.clip(rms / self._agc_peak, 0.0, 1.0))

        raw_spec = np.array(
            [float(np.clip(np.mean(fft_mag[m]) * 1.35, 0.0, 1.0)) for m in self._bin_masks],
            dtype=np.float32,
        )

        # Beat / transient detector on bass
        self._bass_history = 0.92 * self._bass_history + 0.08 * raw_bass
        if raw_bass > self._bass_history * 1.28 and raw_bass > 0.18:
            self._beat_val = 1.0
        else:
            self._beat_val *= 0.86

        with self._lock:
            f = self._features
            f.bass = self._smooth(f.bass, raw_bass, 0.55, 0.12)
            f.low_mid = self._smooth(f.low_mid, raw_low_mid, 0.45, 0.12)
            f.mid = self._smooth(f.mid, raw_mid, 0.40, 0.12)
            f.high = self._smooth(f.high, raw_high, 0.45, 0.15)
            f.energy = self._smooth(f.energy, raw_energy, 0.40, 0.10)
            f.beat = self._beat_val
            # Smooth spectrum bins
            attack_mask = raw_spec > f.spectrum
            alpha = np.where(attack_mask, 0.50, 0.14).astype(np.float32)
            f.spectrum = f.spectrum + alpha * (raw_spec - f.spectrum)
            f.active = True
            f.source_name = source_name

    def _process_demo(self, t: float, source_name: str = "Demo (Synthetic)") -> None:
        bass = 0.25 + 0.20 * max(0.0, math.sin(t * 2.1)) ** 2
        low_mid = 0.22 + 0.15 * math.sin(t * 1.3 + 0.7)
        mid = 0.25 + 0.18 * math.sin(t * 0.9 + 1.4)
        high = 0.18 + 0.14 * math.sin(t * 3.1 + 2.0)
        beat = max(0.0, math.sin(t * 2.1)) ** 8

        x = np.linspace(0.0, 4.0 * math.pi, self.num_bins, dtype=np.float32)
        spec = (
            0.22
            + 0.15 * np.sin(x - t * 2.0)
            + 0.10 * np.cos(x * 2.3 + t * 1.3)
        ).astype(np.float32)
        spec = np.clip(spec, 0.02, 0.65)

        with self._lock:
            f = self._features
            f.bass = self._smooth(f.bass, bass, 0.15, 0.08)
            f.low_mid = self._smooth(f.low_mid, low_mid, 0.15, 0.08)
            f.mid = self._smooth(f.mid, mid, 0.15, 0.08)
            f.high = self._smooth(f.high, high, 0.15, 0.08)
            f.energy = self._smooth(f.energy, 0.30, 0.15, 0.08)
            f.beat = float(beat * 0.6)
            f.spectrum = f.spectrum + 0.15 * (spec - f.spectrum)
            f.active = False
            f.source_name = source_name
