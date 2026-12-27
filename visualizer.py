"""OpenGL shader-based mathematical curve visualizer with strict dark luminance cap."""

from __future__ import annotations

import math
import random
import time
from typing import Tuple

import moderngl
import numpy as np

from audio import AudioFeatures
from now_playing import TrackInfo


CURVE_VERTEX_SHADER = """
#version 330
in vec2 in_pos;
in vec3 in_color;
in float in_alpha;

out vec3 v_color;
out float v_alpha;

uniform float u_aspect;
uniform float u_point_size;

void main() {
    vec2 pos = in_pos;
    pos.x /= u_aspect;
    gl_Position = vec4(pos, 0.0, 1.0);
    gl_PointSize = u_point_size;
    v_color = in_color;
    v_alpha = in_alpha;
}
"""

CURVE_FRAGMENT_SHADER = """
#version 330
in vec3 v_color;
in float v_alpha;
out vec4 f_color;

uniform int u_is_points;

void main() {
    float alpha = v_alpha;
    if (u_is_points == 1) {
        vec2 c = gl_PointCoord - vec2(0.5);
        float d = length(c);
        if (d > 0.5) discard;
        alpha *= smoothstep(0.5, 0.05, d);
    }
    f_color = vec4(v_color * alpha, alpha);
}
"""

QUAD_VERTEX_SHADER = """
#version 330
in vec2 in_pos;
out vec2 v_uv;

void main() {
    v_uv = in_pos * 0.5 + 0.5;
    gl_Position = vec4(in_pos, 0.0, 1.0);
}
"""

FADE_FRAGMENT_SHADER = """
#version 330
in vec2 v_uv;
out vec4 f_color;

uniform sampler2D u_tex;
uniform float u_decay;

void main() {
    vec3 col = texture(u_tex, v_uv).rgb * u_decay;
    // Slight dark floor clamp so trails vanish cleanly to pure black
    col = max(col - vec3(0.0015), vec3(0.0));
    f_color = vec4(col, 1.0);
}
"""

OVERLAY_VERTEX_SHADER = """
#version 330
in vec2 in_pos;
in vec2 in_uv;
out vec2 v_uv;

void main() {
    v_uv = in_uv;
    gl_Position = vec4(in_pos, 0.0, 1.0);
}
"""

OVERLAY_FRAGMENT_SHADER = """
#version 330
in vec2 v_uv;
out vec4 f_color;

uniform sampler2D u_tex;
uniform float u_alpha;

void main() {
    vec4 tex = texture(u_tex, v_uv);
    f_color = vec4(tex.rgb, tex.a * u_alpha);
}
"""

POST_FRAGMENT_SHADER = """
#version 330
in vec2 v_uv;
out vec4 f_color;

uniform sampler2D u_tex;
uniform vec2 u_texel_size;
uniform float u_max_brightness;
uniform float u_bass;
uniform float u_energy;
uniform float u_beat;
uniform float u_pulse_strength;

void main() {
    vec3 center = texture(u_tex, v_uv).rgb;

    // Subtle 4-tap soft glow
    vec3 glow = vec3(0.0);
    float r = 2.0 + u_bass * 2.5;
    glow += texture(u_tex, v_uv + vec2(r, 0.0) * u_texel_size).rgb;
    glow += texture(u_tex, v_uv - vec2(r, 0.0) * u_texel_size).rgb;
    glow += texture(u_tex, v_uv + vec2(0.0, r) * u_texel_size).rgb;
    glow += texture(u_tex, v_uv - vec2(0.0, r) * u_texel_size).rgb;
    glow *= 0.25;

    vec3 col = center * 0.95 + glow * 0.45;

    // Brightness pulse driven by music volume (energy), bass, and beat
    float pulse = mix(1.0, 0.72 + 0.40 * u_bass + 0.28 * u_energy + 0.22 * u_beat, u_pulse_strength);
    col *= pulse;

    // Soft Reinhard tone-mapping to prevent blown-out white regions
    col = col / (vec3(1.0) + col * 0.72);
    col *= max(1.0, u_max_brightness * 1.15);

    // Very gentle edge vignette so curves flowing off-screen stay visible
    vec2 d = v_uv - vec2(0.5);
    float vignette = 1.0 - dot(d, d) * 0.20;
    col *= clamp(vignette, 0.75, 1.0);

    // Dynamic luminance cap that pulses with bass/beat while staying comfortable
    float dynamic_cap = u_max_brightness * mix(1.0, 0.78 + 0.28 * u_bass + 0.16 * u_beat, u_pulse_strength);
    float luma = dot(col, vec3(0.2126, 0.7152, 0.0722));
    if (luma > dynamic_cap) {
        col *= (dynamic_cap / max(luma, 1e-5));
    }

    f_color = vec4(col, 1.0);
}
"""

OVERLAY_VERTEX_SHADER = """
#version 330
in vec2 in_pos;
in vec2 in_uv;
out vec2 v_uv;

void main() {
    v_uv = in_uv;
    gl_Position = vec4(in_pos, 0.0, 1.0);
}
"""

OVERLAY_FRAGMENT_SHADER = """
#version 330
in vec2 v_uv;
out vec4 f_color;

uniform sampler2D u_tex;
uniform float u_alpha;

void main() {
    vec4 tex = texture(u_tex, v_uv);
    f_color = vec4(tex.rgb, tex.a * u_alpha);
}
"""


# Curated rich, saturated dark-friendly palettes (each has 3 RGB stops)
PALETTES = [
    ("Neon Abyss", (0.10, 0.75, 0.95), (0.58, 0.20, 0.95), (0.95, 0.20, 0.55)),
    ("Aurora", (0.10, 0.90, 0.55), (0.15, 0.65, 0.95), (0.65, 0.25, 0.90)),
    ("Solar Ember", (0.95, 0.30, 0.15), (0.95, 0.65, 0.12), (0.75, 0.15, 0.55)),
    ("Bioluminescent", (0.05, 0.85, 0.85), (0.20, 0.40, 0.98), (0.20, 0.95, 0.50)),
    ("Prism", (0.92, 0.22, 0.45), (0.25, 0.85, 0.92), (0.95, 0.78, 0.20)),
]

MODE_NAMES = [
    "Lissajous Harmonics",
    "Epitrochoid Spirograph",
    "Polar Audio Mandala",
    "Clifford Strange Attractor",
    "Binary Ring",
    "Binary Horizon",
    "Flurry",
    "Drift",
    "Cubic Grid",
    "CWaves",
]

HOLIDAY_PALETTES = [
    ("Winter Ice", (0.20, 0.78, 0.98), (0.72, 0.86, 0.98), (0.18, 0.36, 0.88)),
    ("Pine & Gold", (0.12, 0.78, 0.42), (0.98, 0.74, 0.18), (0.92, 0.16, 0.24)),
    ("Midnight Champagne", (0.96, 0.78, 0.28), (0.85, 0.42, 0.22), (0.58, 0.22, 0.86)),
]

SNOW_PALETTE = [
    ("Snow", (0.96, 0.98, 1.00), (0.76, 0.82, 0.90), (0.48, 0.74, 0.98)),
]

HOLIDAY_MODE_NAMES = [
    "Fractal Snowflake",
    "3D Spiral Tree",
    "New Year Fireworks",
    "Winter Snowfall",
    "Shooting Stars",
]


def _hsv_palette(
    t: np.ndarray,
    palette_idx: int,
    hue_shift: float,
    palettes: list = PALETTES,
) -> np.ndarray:
    """Sample smoothly along a 3-stop RGB palette with subtle hue drift."""
    _, c0, c1, c2 = palettes[palette_idx % len(palettes)]
    p = (t + hue_shift) % 1.0
    rgb = np.empty((len(t), 3), dtype=np.float32)

    m1 = p < 0.3333
    m2 = (p >= 0.3333) & (p < 0.6666)
    m3 = p >= 0.6666

    c0_arr = np.array(c0, dtype=np.float32)
    c1_arr = np.array(c1, dtype=np.float32)
    c2_arr = np.array(c2, dtype=np.float32)

    u1 = (p[m1] * 3.0)[:, None]
    rgb[m1] = c0_arr * (1.0 - u1) + c1_arr * u1

    u2 = ((p[m2] - 0.3333) * 3.0)[:, None]
    rgb[m2] = c1_arr * (1.0 - u2) + c2_arr * u2

    u3 = ((p[m3] - 0.6666) * 3.0)[:, None]
    rgb[m3] = c2_arr * (1.0 - u3) + c0_arr * u3

    return rgb


class MathVisualizer:
    """Renders audio-reactive mathematical curves using ModernGL."""

    def __init__(
        self,
        ctx: moderngl.Context,
        width: int,
        height: int,
        max_brightness: float = 0.55,
        initial_mode: int | None = None,
        initial_palette: int | None = None,
        cycle_interval: float = 120.0,
        auto_cycle: bool = True,
        random_cycle: bool = True,
        pulse_strength: float = 1.0,
        binary_speed: float = 1.0,
        holiday_mode: bool = False,
    ) -> None:
        self.ctx = ctx
        self.width = width
        self.height = height
        self.max_brightness = max_brightness
        self.holiday_mode = holiday_mode
        self._active_modes = HOLIDAY_MODE_NAMES if holiday_mode else MODE_NAMES
        self._active_palettes = HOLIDAY_PALETTES if holiday_mode else PALETTES
        if initial_mode is None:
            self.mode = random.randrange(len(self._active_modes))
        else:
            self.mode = initial_mode % len(self._active_modes)
        if initial_palette is None:
            self.palette_idx = random.randrange(len(self._active_palettes))
        else:
            self.palette_idx = initial_palette % len(self._active_palettes)
        self.auto_cycle = auto_cycle
        self.random_cycle = random_cycle
        self.cycle_interval = cycle_interval
        self.pulse_strength = pulse_strength
        self.binary_speed = binary_speed

        self._start_time = time.monotonic()
        self._last_mode_switch = self._start_time
        self._phase = 0.0
        self._hue_shift = 0.0

        # Compile shaders
        self.curve_prog = ctx.program(
            vertex_shader=CURVE_VERTEX_SHADER,
            fragment_shader=CURVE_FRAGMENT_SHADER,
        )
        self.fade_prog = ctx.program(
            vertex_shader=QUAD_VERTEX_SHADER,
            fragment_shader=FADE_FRAGMENT_SHADER,
        )
        self.post_prog = ctx.program(
            vertex_shader=QUAD_VERTEX_SHADER,
            fragment_shader=POST_FRAGMENT_SHADER,
        )
        self.overlay_prog = ctx.program(
            vertex_shader=OVERLAY_VERTEX_SHADER,
            fragment_shader=OVERLAY_FRAGMENT_SHADER,
        )

        # Fullscreen quad
        quad_verts = np.array([-1.0, -1.0, 1.0, -1.0, -1.0, 1.0, 1.0, 1.0], dtype=np.float32)
        self.quad_vbo = ctx.buffer(quad_verts.tobytes())
        self.fade_vao = ctx.simple_vertex_array(self.fade_prog, self.quad_vbo, "in_pos")
        self.post_vao = ctx.simple_vertex_array(self.post_prog, self.quad_vbo, "in_pos")

        # Track info text overlay resources
        self.overlay_vbo = ctx.buffer(reserve=4 * 4 * 4, dynamic=True)
        self.overlay_vao = ctx.vertex_array(
            self.overlay_prog,
            [(self.overlay_vbo, "2f 2f", "in_pos", "in_uv")],
        )
        self._track_tex: moderngl.Texture | None = None
        self._track_key: tuple[str, str, bool] = ("", "", False)
        self._track_size: tuple[int, int] = (0, 0)
        self._track_corner: int = random.randrange(4)  # 0: BL, 1: BR, 2: TL, 3: TR
        self._track_corner_time: float = self._start_time

        # Dynamic vertex buffer for curves (max 24,000 vertices)
        self.max_verts = 24000
        self.curve_vbo = ctx.buffer(reserve=self.max_verts * 6 * 4, dynamic=True)
        self.curve_vao = ctx.vertex_array(
            self.curve_prog,
            [(self.curve_vbo, "2f 3f 1f", "in_pos", "in_color", "in_alpha")],
        )

        # Ping-pong FBOs for trail persistence
        self.fbo_a, self.tex_a = self._create_fbo(width, height)
        self.fbo_b, self.tex_b = self._create_fbo(width, height)
        self._ping = True

        ctx.enable(moderngl.BLEND)
        ctx.enable(moderngl.PROGRAM_POINT_SIZE)

        # Persistent particle systems for XScreenSaver-style Binary Ring & Horizon
        self._rng = np.random.default_rng(42)
        self._init_binary_ring()
        self._init_binary_horizon()
        self._init_flurry()
        self._init_drift()
        self._init_cubic_grid()
        self._init_fireworks()
        self._init_snowfall()
        self._init_tree_baubles()
        self._init_tree_bg_snow()
        self._init_snowflakes()
        self._init_shooting_stars()

    def _create_fbo(self, w: int, h: int) -> Tuple[moderngl.Framebuffer, moderngl.Texture]:
        tex = self.ctx.texture((w, h), 4, dtype="f2")
        tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        tex.repeat_x = False
        tex.repeat_y = False
        fbo = self.ctx.framebuffer(color_attachments=[tex])
        fbo.clear(0.0, 0.0, 0.0, 1.0)
        return fbo, tex

    def resize(self, width: int, height: int) -> None:
        if width <= 0 or height <= 0:
            return
        self.width = width
        self.height = height
        self.fbo_a.release()
        self.tex_a.release()
        self.fbo_b.release()
        self.tex_b.release()
        self.fbo_a, self.tex_a = self._create_fbo(width, height)
        self.fbo_b, self.tex_b = self._create_fbo(width, height)

    def next_mode(self) -> str:
        self.mode = (self.mode + 1) % len(self._active_modes)
        self._last_mode_switch = time.monotonic()
        return self._active_modes[self.mode]

    def random_next_mode(self) -> str:
        choices = [i for i in range(len(self._active_modes)) if i != self.mode]
        if choices:
            self.mode = random.choice(choices)
        self.palette_idx = random.randrange(len(self._active_palettes))
        self._last_mode_switch = time.monotonic()
        return self._active_modes[self.mode]

    def next_palette(self) -> str:
        self.palette_idx = (self.palette_idx + 1) % len(self._active_palettes)
        return self._active_palettes[self.palette_idx][0]

    def adjust_brightness(self, delta: float) -> float:
        self.max_brightness = float(np.clip(self.max_brightness + delta, 0.15, 2.00))
        return self.max_brightness

    def render(
        self,
        features: AudioFeatures,
        dt: float,
        track: TrackInfo | None = None,
    ) -> None:
        now = time.monotonic()
        t = now - self._start_time

        if self.auto_cycle and self.cycle_interval > 0 and (now - self._last_mode_switch >= self.cycle_interval):
            if self.random_cycle:
                self.random_next_mode()
            else:
                self.next_mode()

        # Advance internal animation phase faster on higher energy/highs
        self._phase += dt * (0.65 + features.mid * 1.4 + features.high * 0.8)
        self._hue_shift = (self._hue_shift + dt * (0.025 + features.high * 0.08)) % 1.0

        src_tex = self.tex_a if self._ping else self.tex_b
        dst_fbo = self.fbo_b if self._ping else self.fbo_a
        self._ping = not self._ping

        # 1. Fade previous frame into dst_fbo
        dst_fbo.use()
        self.ctx.blend_func = (moderngl.ONE, moderngl.ZERO)
        src_tex.use(0)
        self.fade_prog["u_tex"] = 0
        if (not self.holiday_mode and self.mode in (4, 5, 6, 7)) or (
            self.holiday_mode and self.mode in (2, 3)
        ):
            # Longer filament/glow persistence for particle & firework modes
            self.fade_prog["u_decay"] = 0.955 - min(features.beat * 0.015, 0.015)
        else:
            self.fade_prog["u_decay"] = 0.89 - min(features.beat * 0.05, 0.05)
        self.fade_vao.render(moderngl.TRIANGLE_STRIP)

        # 2. Draw mathematical curves with additive blending into dst_fbo
        self.ctx.blend_func = (moderngl.ONE, moderngl.ONE)
        aspect = self.width / max(self.height, 1)
        self.curve_prog["u_aspect"] = aspect

        if self.holiday_mode:
            if self.mode == 0:
                self._draw_snowflake(dt, features)
            elif self.mode == 1:
                self._draw_spiral_tree(dt, features)
            elif self.mode == 2:
                self._draw_fireworks(dt, features)
            elif self.mode == 3:
                self._draw_snowfall(dt, features)
            else:
                self._draw_shooting_stars(dt, features)
        elif self.mode == 0:
            self._draw_lissajous(t, features)
        elif self.mode == 1:
            self._draw_epitrochoid(t, features)
        elif self.mode == 2:
            self._draw_polar_mandala(t, features)
        elif self.mode == 3:
            self._draw_clifford_attractor(t, features)
        elif self.mode == 4:
            self._draw_binary_ring(dt, features)
        elif self.mode == 5:
            self._draw_binary_horizon(dt, features)
        elif self.mode == 6:
            self._draw_flurry(dt, features)
        elif self.mode == 7:
            self._draw_drift(t, features)
        elif self.mode == 8:
            self._draw_cubic_grid(t, features)
        else:
            self._draw_cwaves(t, features)

        # 3. Post-process & tone-map dst_fbo -> screen
        self.ctx.screen.use()
        self.ctx.blend_func = (moderngl.ONE, moderngl.ZERO)
        dst_tex = self.tex_b if src_tex is self.tex_a else self.tex_a
        dst_tex.use(0)
        self.post_prog["u_tex"] = 0
        self.post_prog["u_texel_size"] = (1.0 / self.width, 1.0 / self.height)
        self.post_prog["u_max_brightness"] = self.max_brightness
        self.post_prog["u_bass"] = features.bass
        self.post_prog["u_energy"] = features.energy
        self.post_prog["u_beat"] = features.beat
        self.post_prog["u_pulse_strength"] = self.pulse_strength
        self.post_vao.render(moderngl.TRIANGLE_STRIP)

        if track is not None and track.is_valid:
            self._draw_track_overlay(track)

    def _draw_track_overlay(self, track: TrackInfo) -> None:
        now = time.monotonic()
        cycle_s = 15.0
        fade_s = 1.2
        elapsed = now - self._track_corner_time
        if elapsed >= cycle_s:
            choices = [c for c in range(4) if c != self._track_corner]
            self._track_corner = random.choice(choices)
            self._track_corner_time = now
            elapsed = 0.0

        # Smoothstep fade-in (0..fade_s) and fade-out (cycle_s-fade_s..cycle_s)
        if elapsed < fade_s:
            u = elapsed / fade_s
            fade_mult = u * u * (3.0 - 2.0 * u)
        elif elapsed > cycle_s - fade_s:
            u = max(0.0, (cycle_s - elapsed) / fade_s)
            fade_mult = u * u * (3.0 - 2.0 * u)
        else:
            fade_mult = 1.0

        is_right = self._track_corner in (1, 3)
        is_top = self._track_corner in (2, 3)

        key = (track.artist, track.title, is_right)
        if key != self._track_key or self._track_tex is None:
            import pygame

            if not pygame.font.get_init():
                pygame.font.init()

            ui_scale = min(self.width / 1920.0, 1.0)
            title_px = max(38, int(round(96 * ui_scale)))
            artist_px = max(28, int(round(72 * ui_scale)))
            title_font = pygame.font.SysFont("notosans,liberationsans,sans", title_px, bold=False)
            artist_font = pygame.font.SysFont("notosans,liberationsans,sans", artist_px, bold=False)

            title_text = track.title[:72]
            artist_text = track.artist[:72]

            title_surf = (
                title_font.render(title_text, True, (175, 185, 198))
                if title_text
                else None
            )
            artist_surf = (
                artist_font.render(artist_text, True, (125, 135, 150))
                if artist_text
                else None
            )

            pad_x, pad_y = 26, 16
            gap = 8 if (title_surf and artist_surf) else 0
            w = max(
                title_surf.get_width() if title_surf else 0,
                artist_surf.get_width() if artist_surf else 0,
            ) + pad_x * 2
            h = (
                (title_surf.get_height() if title_surf else 0)
                + (artist_surf.get_height() if artist_surf else 0)
                + gap
                + pad_y * 2
            )

            if w <= 0 or h <= 0:
                return

            surf = pygame.Surface((w, h), pygame.SRCALPHA)
            surf.fill((0, 0, 0, 110))
            y_cursor = pad_y
            if title_surf is not None:
                tx = (w - pad_x - title_surf.get_width()) if is_right else pad_x
                surf.blit(title_surf, (tx, y_cursor))
                y_cursor += title_surf.get_height() + gap
            if artist_surf is not None:
                ax = (w - pad_x - artist_surf.get_width()) if is_right else pad_x
                surf.blit(artist_surf, (ax, y_cursor))

            raw = pygame.image.tostring(surf, "RGBA", True)
            if self._track_tex is not None:
                self._track_tex.release()
            self._track_tex = self.ctx.texture((w, h), 4, data=raw)
            self._track_tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
            self._track_size = (w, h)
            self._track_key = key

        if self._track_tex is None:
            return

        w, h = self._track_size
        wide_w = w
        low_h = h * 0.90

        margin_x = 36.0
        margin_y = 30.0
        max_w = max(self.width - 2.0 * margin_x, 100.0)
        fit = min(1.0, max_w / max(wide_w, 1.0))
        draw_w = wide_w * fit
        draw_h = low_h * fit

        if is_right:
            x1 = 1.0 - (2.0 * margin_x) / max(self.width, 1)
            x0 = x1 - (2.0 * draw_w) / max(self.width, 1)
        else:
            x0 = -1.0 + (2.0 * margin_x) / max(self.width, 1)
            x1 = x0 + (2.0 * draw_w) / max(self.width, 1)

        if is_top:
            y1 = 1.0 - (2.0 * margin_y) / max(self.height, 1)
            y0 = y1 - (2.0 * draw_h) / max(self.height, 1)
        else:
            y0 = -1.0 + (2.0 * margin_y) / max(self.height, 1)
            y1 = y0 + (2.0 * draw_h) / max(self.height, 1)

        quad = np.array(
            [
                x0, y0, 0.0, 0.0,
                x1, y0, 1.0, 0.0,
                x0, y1, 0.0, 1.0,
                x1, y1, 1.0, 1.0,
            ],
            dtype=np.float32,
        )
        self.overlay_vbo.write(quad.tobytes())
        self.ctx.blend_func = (moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA)
        self._track_tex.use(0)
        self.overlay_prog["u_tex"] = 0
        self.overlay_prog["u_alpha"] = 0.50 * fade_mult
        self.overlay_vao.render(moderngl.TRIANGLE_STRIP)

    def _upload_and_draw(
        self,
        pos: np.ndarray,
        colors: np.ndarray,
        alpha: np.ndarray,
        primitive: int,
        point_size: float = 2.5,
        is_points: bool = False,
    ) -> None:
        n = min(len(pos), self.max_verts)
        if n == 0:
            return
        data = np.empty((n, 6), dtype=np.float32)
        data[:, 0:2] = pos[:n]
        data[:, 2:5] = colors[:n]
        data[:, 5] = alpha[:n]
        self.curve_vbo.write(data.tobytes())
        self.curve_prog["u_point_size"] = point_size
        self.curve_prog["u_is_points"] = 1 if is_points else 0
        self.curve_vao.render(primitive, vertices=n)

    def _draw_lissajous(self, t: float, f: AudioFeatures) -> None:
        n = 2200
        aspect = self.width / max(self.height, 1)
        theta = np.linspace(0.0, 2.0 * np.pi, n, dtype=np.float32)
        p = self._phase * 0.42
        a = 3.0 + math.floor(f.mid * 3.0) * 0.5
        b = 4.0 + math.sin(p * 0.3) * 1.5
        scale = 1.16 + f.bass * 0.34 + f.beat * 0.12

        # Draw 3 layered harmonic ribbons sweeping beyond the screen edges
        for layer in range(3):
            delta = p * (0.55 + layer * 0.12) + layer * 0.45
            x = scale * np.sin(a * theta + delta) * (1.0 - layer * 0.08)
            y = scale * np.sin(b * theta + f.low_mid * 1.2) * (1.0 - layer * 0.08)

            rot = p * 0.15 + layer * 0.25
            cr, sr = math.cos(rot), math.sin(rot)
            rx = (x * cr - y * sr) * max(aspect * 0.86, 1.0)
            ry = x * sr + y * cr

            pos = np.column_stack((rx, ry)).astype(np.float32)
            col_t = (theta / (2.0 * np.pi) + layer * 0.28) % 1.0
            colors = _hsv_palette(col_t, self.palette_idx, self._hue_shift)
            alpha = np.full(n, 0.18 + f.energy * 0.14, dtype=np.float32)
            self._upload_and_draw(pos, colors, alpha, moderngl.LINE_LOOP)

    def _draw_epitrochoid(self, t: float, f: AudioFeatures) -> None:
        n = 3000
        aspect = self.width / max(self.height, 1)
        loops = 6.0
        theta = np.linspace(0.0, loops * 2.0 * np.pi, n, dtype=np.float32)
        p = self._phase * 0.12

        # Keep ratio smooth (time-driven) so audio never whips the inner loops frantically
        R = 0.45
        r = 0.14 + 0.045 * math.sin(p * 0.35)
        d = 0.24 + f.mid * 0.14 + f.beat * 0.04
        ratio = (R + r) / max(r, 0.02)

        x = (R + r) * np.cos(theta) - d * np.cos(ratio * theta + p * 0.28)
        y = (R + r) * np.sin(theta) - d * np.sin(ratio * theta + p * 0.28)

        norm = max(R + r + d, 1.0)
        pulse_scale = 1.35 + f.bass * 0.22 + f.beat * 0.07
        x = (x / norm) * pulse_scale * max(aspect * 0.85, 1.0)
        y = (y / norm) * pulse_scale

        rot = p * 0.10
        cr, sr = math.cos(rot), math.sin(rot)
        rx = x * cr - y * sr
        ry = x * sr + y * cr

        pos = np.column_stack((rx, ry)).astype(np.float32)
        col_t = (theta / (loops * 2.0 * np.pi)) % 1.0
        colors = _hsv_palette(col_t, self.palette_idx, self._hue_shift)
        alpha = np.full(n, 0.20 + f.energy * 0.16, dtype=np.float32)
        self._upload_and_draw(pos, colors, alpha, moderngl.LINE_STRIP)

    def _draw_polar_mandala(self, t: float, f: AudioFeatures) -> None:
        n = 1024
        aspect = self.width / max(self.height, 1)
        theta = np.linspace(0.0, 2.0 * np.pi, n, endpoint=False, dtype=np.float32)

        spec = f.spectrum
        sym_spec = np.concatenate([spec, spec[::-1]])
        spec_interp = np.interp(
            np.linspace(0.0, len(sym_spec) - 1, n, dtype=np.float32),
            np.arange(len(sym_spec), dtype=np.float32),
            sym_spec,
        )

        petals = 6.0 + round(f.mid * 4.0)
        for ring in range(3):
            base_r = 0.44 + ring * 0.34 + f.bass * 0.16
            wave = 0.22 * np.sin(petals * theta + self._phase * (1.2 - ring * 0.35))
            r = base_r + wave + spec_interp * (0.38 - ring * 0.05)

            rot = self._phase * (0.15 if ring % 2 == 0 else -0.15)
            ang = theta + rot
            px = r * np.cos(ang) * max(aspect * 0.78, 1.0)
            py = r * np.sin(ang)
            pos = np.column_stack((px, py)).astype(np.float32)

            col_t = (theta / (2.0 * np.pi) + ring * 0.33) % 1.0
            colors = _hsv_palette(col_t, self.palette_idx, self._hue_shift)
            alpha = np.full(n, 0.24 + f.high * 0.14, dtype=np.float32)
            self._upload_and_draw(pos, colors, alpha, moderngl.LINE_LOOP)

    def _draw_clifford_attractor(self, t: float, f: AudioFeatures) -> None:
        n = 9000
        aspect = self.width / max(self.height, 1)
        a = -1.4 + 0.35 * math.sin(self._phase * 0.22) + f.bass * 0.18
        b = 1.6 + 0.30 * math.cos(self._phase * 0.17) + f.mid * 0.18
        c = 1.0 + 0.35 * math.sin(self._phase * 0.31)
        d = 0.7 + 0.35 * math.cos(self._phase * 0.27) + f.high * 0.20

        xs = np.empty(n, dtype=np.float32)
        ys = np.empty(n, dtype=np.float32)
        x, y = 0.1, 0.1
        sx = 0.62 * max(aspect * 0.75, 1.0)
        sy = 0.62
        for i in range(n):
            nx = math.sin(a * y) + c * math.cos(a * x)
            ny = math.sin(b * x) + d * math.cos(b * y)
            x, y = nx, ny
            xs[i] = x * sx
            ys[i] = y * sy

        pos = np.column_stack((xs, ys)).astype(np.float32)
        col_t = np.linspace(0.0, 1.0, n, dtype=np.float32)
        colors = _hsv_palette(col_t, self.palette_idx, self._hue_shift)
        alpha = np.full(n, 0.14 + f.energy * 0.12, dtype=np.float32)
        self._upload_and_draw(
            pos,
            colors,
            alpha,
            moderngl.POINTS,
            point_size=2.2 + f.beat * 1.4,
            is_points=True,
        )

    def _init_binary_ring(self, n: int = 3500) -> None:
        self._br_n = n
        self._br_angle = self._rng.uniform(0.0, 2.0 * np.pi, n).astype(np.float32)
        self._br_r = np.full(n, 0.34, dtype=np.float32)
        self._br_polarity = np.where(self._rng.random(n) < 0.5, -1.0, 1.0).astype(
            np.float32
        )
        self._br_theta = self._br_angle + np.where(
            self._br_polarity > 0, 0.0, np.pi
        ).astype(np.float32)
        self._br_x = self._br_r * np.cos(self._br_angle)
        self._br_y = self._br_r * np.sin(self._br_angle)
        self._br_age = self._rng.uniform(0.0, 1.0, n).astype(np.float32)

    def _init_binary_horizon(self, n: int = 6000) -> None:
        self._bh_n = n
        self._bh_x = self._rng.uniform(-1.0, 1.0, n).astype(np.float32)
        self._bh_y = np.zeros(n, dtype=np.float32)
        self._bh_polarity = np.where(self._rng.random(n) < 0.5, -1.0, 1.0).astype(
            np.float32
        )
        self._bh_theta = np.where(
            self._bh_polarity > 0, np.pi * 0.5, -np.pi * 0.5
        ).astype(np.float32)
        self._bh_age = self._rng.uniform(0.0, 1.0, n).astype(np.float32)
        self._bh_rand_speed = self._rng.uniform(0.75, 1.30, n).astype(np.float32)
        self._bh_overlap = self._rng.uniform(0.0, 0.03, n).astype(np.float32)

    def _draw_binary_ring(self, dt: float, f: AudioFeatures) -> None:
        n = self._br_n
        aspect = self.width / max(self.height, 1)
        px = self._br_x.copy()
        py = self._br_y.copy()

        # Map particle angle to 64-bin audio spectrum
        norm_ang = (np.arctan2(py, px) + np.pi) / (2.0 * np.pi)
        spec_idx = np.clip((norm_ang * len(f.spectrum)).astype(np.int32), 0, len(f.spectrum) - 1)
        spec_val = f.spectrum[spec_idx]

        # Organic J. Tarbell-style angular curl + smooth audio reactivity
        curl = (
            self._rng.normal(0.0, 0.055 + f.high * 0.12, n).astype(np.float32)
            + 0.045 * np.sin(self._br_theta * 3.0 + self._phase) * self._br_polarity
        )
        self._br_theta += curl * (dt * 60.0) * 0.25

        speed = (
            (0.0009 + f.bass * 0.0020 + spec_val * 0.0018 + f.beat * 0.0010)
            * self.binary_speed
            * (dt * 60.0)
        )
        self._br_x += np.cos(self._br_theta) * speed * max(aspect * 0.85, 1.0)
        self._br_y += np.sin(self._br_theta) * speed
        self._br_age += dt * (0.048 + f.energy * 0.055) * self.binary_speed

        # Respawn particles across multiple concentric rings filling the whole widescreen
        r2 = (self._br_x / max(aspect, 1.0)) ** 2 + self._br_y ** 2
        respawn = (r2 > 2.25) | (self._br_age > 1.0)
        count = int(np.sum(respawn))
        if count > 0:
            ang = self._rng.uniform(0.0, 2.0 * np.pi, count).astype(np.float32)
            base_rings = self._rng.choice(
                np.array([0.36, 0.72, 1.08], dtype=np.float32), size=count
            )
            ring_r = base_rings + f.bass * 0.14
            self._br_x[respawn] = ring_r * np.cos(ang) * max(aspect * 0.85, 1.0)
            self._br_y[respawn] = ring_r * np.sin(ang)
            px[respawn] = self._br_x[respawn]
            py[respawn] = self._br_y[respawn]
            pol = np.where(self._rng.random(count) < 0.5, -1.0, 1.0).astype(np.float32)
            self._br_polarity[respawn] = pol
            self._br_theta[respawn] = ang + np.where(pol > 0, 0.0, np.pi).astype(
                np.float32
            )
            self._br_age[respawn] = 0.0

        # Interleave (prev -> curr) as line segments for smooth continuous filaments
        pos = np.empty((n * 2, 2), dtype=np.float32)
        pos[0::2, 0] = px
        pos[0::2, 1] = py
        pos[1::2, 0] = self._br_x
        pos[1::2, 1] = self._br_y

        # Two contrasting polarity colors from active palette
        col_t = np.where(self._br_polarity > 0, 0.12, 0.62).astype(np.float32)
        col_t = (col_t + self._br_age * 0.15) % 1.0
        col_t_lines = np.repeat(col_t, 2)
        colors = _hsv_palette(col_t_lines, self.palette_idx, self._hue_shift)

        fade = (1.0 - self._br_age) * (0.14 + f.energy * 0.14 + spec_val * 0.12)
        alpha = np.repeat(np.clip(fade, 0.02, 0.40).astype(np.float32), 2)
        self._upload_and_draw(pos, colors, alpha, moderngl.LINES)

    def _draw_binary_horizon(self, dt: float, f: AudioFeatures) -> None:
        n = self._bh_n
        aspect = self.width / max(self.height, 1)
        px = self._bh_x.copy()
        py = self._bh_y.copy()

        # Map horizontal position to 64-bin audio spectrum (symmetrical from center)
        norm_x = np.clip(np.abs(px) / max(aspect, 1.0), 0.0, 0.999)
        spec_idx = (norm_x * len(f.spectrum)).astype(np.int32)
        spec_val = f.spectrum[spec_idx]

        # Wandering path-tracing curl (+30% more randomizer) outward from the horizon line
        curl = (
            self._rng.normal(0.0, 0.065 + f.high * 0.145, n).astype(np.float32)
            + 0.052 * np.sin(px * 4.0 + self._phase) * self._bh_polarity
        )
        self._bh_theta += curl * (dt * 60.0) * 0.25

        speed = (
            (0.0008 + f.bass * 0.0018 + spec_val * 0.0020 + f.beat * 0.0010)
            * self._bh_rand_speed
            * self.binary_speed
            * (dt * 60.0)
        )
        self._bh_x += np.cos(self._bh_theta) * speed * aspect
        dy = np.sin(self._bh_theta) * speed * 1.45
        self._bh_y += dy

        # Soft per-particle 0..3% overlap across center: reflect theta so particles don't slide along a line
        past_upper_limit = (self._bh_polarity > 0) & (self._bh_y < -self._bh_overlap)
        past_lower_limit = (self._bh_polarity < 0) & (self._bh_y > self._bh_overlap)
        bounced = past_upper_limit | past_lower_limit
        if np.any(bounced):
            self._bh_theta[bounced] = -self._bh_theta[bounced]
            self._bh_y[past_upper_limit] = -self._bh_overlap[past_upper_limit]
            self._bh_y[past_lower_limit] = self._bh_overlap[past_lower_limit]
        self._bh_age += dt * (0.038 + f.energy * 0.045) * self.binary_speed

        # Respawn particles that leave past the top/bottom/side edges back onto the horizon line y=0
        respawn = (
            (np.abs(self._bh_y) > 1.25)
            | (np.abs(self._bh_x) > aspect * 1.20)
            | (self._bh_age > 1.0)
        )
        count = int(np.sum(respawn))
        if count > 0:
            new_x = self._rng.uniform(-aspect * 1.15, aspect * 1.15, count).astype(np.float32)
            self._bh_x[respawn] = new_x
            self._bh_y[respawn] = 0.0
            px[respawn] = new_x
            py[respawn] = 0.0
            pol = np.where(self._rng.random(count) < 0.5, -1.0, 1.0).astype(np.float32)
            self._bh_polarity[respawn] = pol
            self._bh_theta[respawn] = np.where(
                pol > 0, np.pi * 0.5, -np.pi * 0.5
            ).astype(np.float32)
            self._bh_age[respawn] = 0.0

        pos = np.empty((n * 2, 2), dtype=np.float32)
        pos[0::2, 0] = px
        pos[0::2, 1] = py
        pos[1::2, 0] = self._bh_x
        pos[1::2, 1] = self._bh_y

        col_t = np.where(self._bh_polarity > 0, 0.08, 0.58).astype(np.float32)
        col_t = (col_t + self._bh_age * 0.18) % 1.0
        col_t_lines = np.repeat(col_t, 2)
        colors = _hsv_palette(col_t_lines, self.palette_idx, self._hue_shift)

        fade = (1.0 - self._bh_age) * (0.14 + f.energy * 0.14 + spec_val * 0.14)
        alpha = np.repeat(np.clip(fade, 0.02, 0.40).astype(np.float32), 2)
        self._upload_and_draw(pos, colors, alpha, moderngl.LINES)

    def _init_flurry(self, n: int = 2400) -> None:
        self._fl_n = n
        self._fl_streams = 5
        self._fl_stream_id = np.arange(n, dtype=np.int32) % self._fl_streams
        self._fl_x = self._rng.uniform(-0.1, 0.1, n).astype(np.float32)
        self._fl_y = self._rng.uniform(-0.1, 0.1, n).astype(np.float32)
        self._fl_vx = self._rng.normal(0.0, 0.01, n).astype(np.float32)
        self._fl_vy = self._rng.normal(0.0, 0.01, n).astype(np.float32)
        self._fl_age = self._rng.uniform(0.0, 1.0, n).astype(np.float32)

    def _draw_flurry(self, dt: float, f: AudioFeatures) -> None:
        n = self._fl_n
        px = self._fl_x.copy()
        py = self._fl_y.copy()

        # 5 swirling spark emitters orbiting calmly around the center
        p = self._phase * 0.38
        angles = (
            p * 0.9
            + np.arange(self._fl_streams, dtype=np.float32)
            * (2.0 * np.pi / self._fl_streams)
        )
        aspect = self.width / max(self.height, 1)
        orbit_r = 0.52 + 0.24 * math.sin(p * 0.5) + f.bass * 0.30
        cx = orbit_r * np.cos(angles) * max(aspect * 0.88, 1.0)
        cy = orbit_r * np.sin(angles * 1.3 + p * 0.3) * 1.15

        tx = cx[self._fl_stream_id]
        ty = cy[self._fl_stream_id]

        # Tangential swirl + central attraction
        dx = tx - self._fl_x
        dy = ty - self._fl_y
        dist = np.sqrt(dx * dx + dy * dy) + 1e-4

        pull = (0.00035 + f.mid * 0.00060) * (dt * 60.0)
        swirl = (0.00095 + f.high * 0.00120 + f.beat * 0.00065) * (dt * 60.0)

        self._fl_vx = self._fl_vx * 0.96 + (dx / dist) * pull - (dy / dist) * swirl
        self._fl_vy = self._fl_vy * 0.96 + (dy / dist) * pull + (dx / dist) * swirl

        self._fl_x += self._fl_vx * (dt * 60.0) * 0.55
        self._fl_y += self._fl_vy * (dt * 60.0) * 0.55
        self._fl_age += dt * (0.16 + f.energy * 0.18)

        respawn = (self._fl_age > 1.0) | (dist > aspect * 1.65)
        count = int(np.sum(respawn))
        if count > 0:
            sids = self._fl_stream_id[respawn]
            self._fl_x[respawn] = cx[sids] + self._rng.normal(0.0, 0.02, count).astype(
                np.float32
            )
            self._fl_y[respawn] = cy[sids] + self._rng.normal(0.0, 0.02, count).astype(
                np.float32
            )
            px[respawn] = self._fl_x[respawn]
            py[respawn] = self._fl_y[respawn]
            ang_out = angles[sids] + self._rng.normal(0.0, 0.5, count).astype(np.float32)
            spd = 0.0035 + f.bass * 0.0065
            self._fl_vx[respawn] = np.cos(ang_out) * spd
            self._fl_vy[respawn] = np.sin(ang_out) * spd
            self._fl_age[respawn] = 0.0

        pos = np.empty((n * 2, 2), dtype=np.float32)
        pos[0::2, 0] = px
        pos[0::2, 1] = py
        pos[1::2, 0] = self._fl_x
        pos[1::2, 1] = self._fl_y

        col_t = ((self._fl_stream_id / self._fl_streams) + self._fl_age * 0.25) % 1.0
        colors = _hsv_palette(np.repeat(col_t, 2), self.palette_idx, self._hue_shift)
        fade = (1.0 - self._fl_age) * (0.16 + f.energy * 0.18)
        alpha = np.repeat(np.clip(fade, 0.02, 0.42).astype(np.float32), 2)
        self._upload_and_draw(pos, colors, alpha, moderngl.LINES)

    def _init_drift(self, n: int = 7500) -> None:
        self._dr_n = n
        self._dr_x = self._rng.uniform(-0.8, 0.8, n).astype(np.float32)
        self._dr_y = self._rng.uniform(-0.8, 0.8, n).astype(np.float32)
        self._dr_c = self._rng.uniform(0.0, 1.0, n).astype(np.float32)

    def _draw_drift(self, t: float, f: AudioFeatures) -> None:
        n = self._dr_n
        p = self._phase * 0.12

        # Drifting IFS affine + sinusoidal flame transforms
        a1 = 0.65 + 0.20 * math.sin(p * 1.1) + f.bass * 0.08
        b1 = -0.35 + 0.25 * math.cos(p * 0.7)
        tx1 = 0.32 * math.sin(p * 0.9)
        ty1 = 0.28 * math.cos(p * 0.8)

        a2 = 0.55 + 0.20 * math.cos(p * 1.3)
        b2 = 0.42 + 0.22 * math.sin(p * 0.6) + f.mid * 0.12
        tx2 = -0.30 * math.cos(p * 1.0)
        ty2 = 0.30 * math.sin(p * 0.7)

        choice = self._rng.integers(0, 3, size=n)
        x = self._dr_x
        y = self._dr_y
        nx = np.empty_like(x)
        ny = np.empty_like(y)

        m0 = choice == 0
        nx[m0] = a1 * x[m0] - b1 * y[m0] + tx1
        ny[m0] = b1 * x[m0] + a1 * y[m0] + ty1
        self._dr_c[m0] = (self._dr_c[m0] + 0.15) * 0.5

        m1 = choice == 1
        nx[m1] = a2 * np.sin(x[m1] * 1.5) - b2 * y[m1] + tx2
        ny[m1] = b2 * x[m1] + a2 * np.sin(y[m1] * 1.5) + ty2
        self._dr_c[m1] = (self._dr_c[m1] + 0.55) * 0.5

        m2 = choice == 2
        r2 = x[m2] * x[m2] + y[m2] * y[m2] + 0.25
        nx[m2] = (x[m2] * np.cos(r2) - y[m2] * np.sin(r2)) * 0.72
        ny[m2] = (x[m2] * np.sin(r2) + y[m2] * np.cos(r2)) * 0.72
        self._dr_c[m2] = (self._dr_c[m2] + 0.85) * 0.5

        # Keep points bounded cleanly
        bad = (np.abs(nx) > 1.5) | (np.abs(ny) > 1.5) | np.isnan(nx) | np.isnan(ny)
        if np.any(bad):
            nb = int(np.sum(bad))
            nx[bad] = self._rng.uniform(-0.5, 0.5, nb).astype(np.float32)
            ny[bad] = self._rng.uniform(-0.5, 0.5, nb).astype(np.float32)

        # Update ~35% of points per frame for calm, smooth fractal drift
        step_mask = self._rng.random(n) < 0.35
        self._dr_x = np.where(step_mask, nx, x)
        self._dr_y = np.where(step_mask, ny, y)

        aspect = self.width / max(self.height, 1)
        scale = 1.18 + f.bass * 0.30 + f.beat * 0.10
        pos = np.column_stack(
            (self._dr_x * scale * max(aspect * 0.78, 1.0), self._dr_y * scale)
        ).astype(np.float32)
        colors = _hsv_palette(self._dr_c, self.palette_idx, self._hue_shift)
        alpha = np.full(n, 0.12 + f.energy * 0.12, dtype=np.float32)
        self._upload_and_draw(
            pos,
            colors,
            alpha,
            moderngl.POINTS,
            point_size=2.0 + f.high * 1.4,
            is_points=True,
        )

    def _init_cubic_grid(self, side: int = 10) -> None:
        coords = np.linspace(-1.0, 1.0, side, dtype=np.float32)
        gx, gy, gz = np.meshgrid(coords, coords, coords, indexing="ij")
        self._cg_pts = np.column_stack((gx.ravel(), gy.ravel(), gz.ravel())).astype(
            np.float32
        )

    def _draw_cubic_grid(self, t: float, f: AudioFeatures) -> None:
        pts = self._cg_pts.copy()
        n = len(pts)

        # Audio-reactive 3D wave ripple through the cubic lattice
        r = np.sqrt(np.sum(pts * pts, axis=1))
        spec_idx = np.clip((r / 1.75 * (len(f.spectrum) - 1)).astype(np.int32), 0, len(f.spectrum) - 1)
        ripple = 1.0 + 0.18 * np.sin(r * 3.5 - self._phase * 2.0) * (0.3 + f.bass * 1.1)
        ripple += f.spectrum[spec_idx] * 0.15
        pts *= ripple[:, None]

        # 3D tumbling rotation
        ax = self._phase * 0.37
        ay = self._phase * 0.53
        az = self._phase * 0.21

        cx, sx = math.cos(ax), math.sin(ax)
        cy, sy = math.cos(ay), math.sin(ay)
        cz, sz = math.cos(az), math.sin(az)

        x, y, z = pts[:, 0], pts[:, 1], pts[:, 2]
        # Rotate X
        y1 = y * cx - z * sx
        z1 = y * sx + z * cx
        # Rotate Y
        x2 = x * cy + z1 * sy
        z2 = -x * sy + z1 * cy
        # Rotate Z
        x3 = x2 * cz - y1 * sz
        y3 = x2 * sz + y1 * cz

        # Perspective projection close to / inside the cubic lattice
        cam_z = 2.05 - f.bass * 0.40 - f.beat * 0.15
        depth = np.maximum(cam_z + z2, 0.55)
        proj_scale = 1.95 / depth
        px = x3 * proj_scale
        py = y3 * proj_scale

        pos = np.column_stack((px, py)).astype(np.float32)
        col_t = ((z2 + 1.5) / 3.0 + r * 0.15) % 1.0
        colors = _hsv_palette(col_t, self.palette_idx, self._hue_shift)
        depth_alpha = np.clip((3.8 - depth) / 2.6, 0.08, 0.55) * (0.7 + f.energy * 0.4)
        self._upload_and_draw(
            pos,
            colors,
            depth_alpha.astype(np.float32),
            moderngl.POINTS,
            point_size=3.2 + f.beat * 1.8,
            is_points=True,
        )

    def _draw_cwaves(self, t: float, f: AudioFeatures) -> None:
        num_waves = 22
        cols = 220
        aspect = self.width / max(self.height, 1)
        x = np.linspace(-aspect * 1.15, aspect * 1.15, cols, dtype=np.float32)

        spec = f.spectrum
        spec_x = np.interp(
            np.linspace(0.0, len(spec) - 1, cols, dtype=np.float32),
            np.arange(len(spec), dtype=np.float32),
            spec,
        )

        for w in range(num_waves):
            frac = w / max(num_waves - 1, 1)
            base_y = -1.12 + frac * 2.24
            freq1 = 2.2 + frac * 2.5 + f.mid * 1.2
            freq2 = 4.5 - frac * 1.8 + f.high * 1.5

            # Overlapping interference waves
            y = (
                base_y
                + (0.14 + f.bass * 0.12) * np.sin(x * freq1 + self._phase * (1.1 + frac * 0.4) + w * 0.4)
                + (0.08 + f.low_mid * 0.10) * np.cos(x * freq2 - self._phase * 0.8 + w * 0.7)
                + spec_x * (0.16 * math.sin(frac * math.pi))
            )

            pos = np.column_stack((x, y)).astype(np.float32)
            col_t = (frac + x * 0.12 + self._phase * 0.04) % 1.0
            colors = _hsv_palette(col_t, self.palette_idx, self._hue_shift)
            alpha = np.full(cols, 0.16 + f.energy * 0.14, dtype=np.float32)
            self._upload_and_draw(pos, colors, alpha, moderngl.LINE_STRIP)

    def _init_snowflakes(self, count: int = 60, snow_n: int = 1200) -> None:
        self._sf_count = count
        self._sf_x = self._rng.uniform(-1.9, 1.9, count).astype(np.float32)
        self._sf_y = self._rng.uniform(-1.25, 1.25, count).astype(np.float32)
        # Skewed range from 0.5x (0.022) up to 4x (0.45)
        self._sf_size = (
            (self._rng.random(count) ** 2.2) * (0.45 - 0.022) + 0.022
        ).astype(np.float32)
        self._sf_speed = self._rng.uniform(0.06, 0.16, count).astype(np.float32)
        self._sf_rot = self._rng.uniform(0.0, 2.0 * np.pi, count).astype(np.float32)
        self._sf_rot_spd = self._rng.uniform(-0.45, 0.45, count).astype(np.float32)
        self._sf_sway = self._rng.uniform(0.0, 2.0 * np.pi, count).astype(np.float32)
        self._sf_shape = self._rng.integers(0, 4, count, dtype=np.int32)
        self._sf_col = self._rng.uniform(0.0, 1.0, count).astype(np.float32)

        # Precompute 4 distinct snowflake line templates in unit radius [-1, 1]
        self._sf_templates: list[np.ndarray] = []
        for shape_id in range(4):
            segs: list[tuple[float, float]] = []
            spokes = 8 if shape_id == 2 else 6
            for k in range(spokes):
                ang = (k / spokes) * 2.0 * np.pi
                ca, sa = math.cos(ang), math.sin(ang)
                arm_len = 1.0 if (shape_id != 2 or k % 2 == 0) else 0.72
                segs.append((0.0, 0.0))
                segs.append((ca * arm_len, sa * arm_len))

                if shape_id == 0:
                    # Dendritic V-branches at 2 levels
                    for frac, blen in ((0.45, 0.34), (0.75, 0.22)):
                        bx, by = ca * frac, sa * frac
                        for side in (-0.65, 0.65):
                            ba = ang + side
                            segs.append((bx, by))
                            segs.append((bx + math.cos(ba) * blen, by + math.sin(ba) * blen))
                elif shape_id == 1:
                    # Hexagonal inner ring + diamond tip
                    next_ang = ((k + 1) / spokes) * 2.0 * np.pi
                    segs.append((ca * 0.45, sa * 0.45))
                    segs.append((math.cos(next_ang) * 0.45, math.sin(next_ang) * 0.45))
                    bx, by = ca * 0.72, sa * 0.72
                    for side in (-0.6, 0.6):
                        ba = ang + side
                        segs.append((bx, by))
                        segs.append((bx + math.cos(ba) * 0.24, by + math.sin(ba) * 0.24))
                elif shape_id == 2:
                    # 8-point star with delicate cross ticks
                    bx, by = ca * (arm_len * 0.65), sa * (arm_len * 0.65)
                    for side in (-0.8, 0.8):
                        ba = ang + side
                        segs.append((bx, by))
                        segs.append((bx + math.cos(ba) * 0.20, by + math.sin(ba) * 0.20))
                else:
                    # Fern-like 3-tier feathery snowflake
                    for frac, blen in ((0.32, 0.26), (0.56, 0.30), (0.80, 0.18)):
                        bx, by = ca * frac, sa * frac
                        for side in (-0.55, 0.55):
                            ba = ang + side
                            segs.append((bx, by))
                            segs.append((bx + math.cos(ba) * blen, by + math.sin(ba) * blen))

            self._sf_templates.append(np.array(segs, dtype=np.float32))

        # Background falling snow particles
        self._sfb_n = snow_n
        self._sfb_x = self._rng.uniform(-2.0, 2.0, snow_n).astype(np.float32)
        self._sfb_y = self._rng.uniform(-1.15, 1.15, snow_n).astype(np.float32)
        self._sfb_z = self._rng.uniform(0.35, 1.0, snow_n).astype(np.float32)
        self._sfb_seed = self._rng.uniform(0.0, 2.0 * np.pi, snow_n).astype(np.float32)
        self._sfb_col = self._rng.uniform(0.0, 1.0, snow_n).astype(np.float32)

    def _draw_snowflake(self, dt: float, f: AudioFeatures) -> None:
        aspect = self.width / max(self.height, 1)
        p = self._phase * 0.35
        wind = 0.06 * math.sin(p * 0.4) + (f.mid - 0.2) * 0.08

        # 1. Background falling snow
        sway_bg = 0.04 * np.sin(self._sfb_y * 3.0 + self._sfb_seed + p)
        self._sfb_x += (wind + sway_bg) * self._sfb_z * dt
        self._sfb_y -= (0.12 + f.bass * 0.10) * self._sfb_z * dt

        wrap_bg = self._sfb_y < -1.15
        if np.any(wrap_bg):
            wc = int(np.sum(wrap_bg))
            self._sfb_y[wrap_bg] = 1.15
            self._sfb_x[wrap_bg] = self._rng.uniform(-aspect * 1.1, aspect * 1.1, wc).astype(
                np.float32
            )
        self._sfb_x = np.where(self._sfb_x > aspect * 1.15, -aspect * 1.15, self._sfb_x)
        self._sfb_x = np.where(self._sfb_x < -aspect * 1.15, aspect * 1.15, self._sfb_x)

        bg_pos = np.column_stack((self._sfb_x, self._sfb_y)).astype(np.float32)
        bg_colors = _hsv_palette(self._sfb_col, 0, 0.0, SNOW_PALETTE)
        bg_alpha = np.clip(
            self._sfb_z * (0.24 + f.high * 0.20 + f.beat * 0.10), 0.08, 0.55
        ).astype(np.float32)
        self._upload_and_draw(
            bg_pos,
            bg_colors,
            bg_alpha,
            moderngl.POINTS,
            point_size=2.2 + f.beat * 1.2,
            is_points=True,
        )

        # 2. Falling multi-shape crystal snowflakes
        self._sf_y -= self._sf_speed * (1.0 + f.bass * 0.35) * dt
        self._sf_x += (wind * 0.8 + 0.045 * np.sin(self._sf_y * 2.5 + self._sf_sway + p)) * dt
        self._sf_rot += self._sf_rot_spd * (1.0 + f.mid * 0.5) * dt

        wrap_sf = self._sf_y < -1.20
        if np.any(wrap_sf):
            wc = int(np.sum(wrap_sf))
            self._sf_y[wrap_sf] = 1.20
            self._sf_x[wrap_sf] = self._rng.uniform(-aspect * 1.05, aspect * 1.05, wc).astype(
                np.float32
            )
            self._sf_shape[wrap_sf] = self._rng.integers(0, 4, wc, dtype=np.int32)

        all_pos = []
        all_col_t = []
        all_alpha = []
        pulse_sz = 1.0 + f.beat * 0.12 + f.bass * 0.10

        for i in range(self._sf_count):
            tmpl = self._sf_templates[int(self._sf_shape[i])]
            sz = float(self._sf_size[i]) * pulse_sz
            cr, sr = math.cos(float(self._sf_rot[i])), math.sin(float(self._sf_rot[i]))

            lx = tmpl[:, 0] * sz
            ly = tmpl[:, 1] * sz
            wx = lx * cr - ly * sr + float(self._sf_x[i])
            wy = lx * sr + ly * cr + float(self._sf_y[i])

            all_pos.append(np.column_stack((wx, wy)))
            all_col_t.append(np.full(len(tmpl), float(self._sf_col[i]), dtype=np.float32))
            all_alpha.append(
                np.full(len(tmpl), 0.32 + f.energy * 0.22 + f.high * 0.12, dtype=np.float32)
            )

        pos = np.vstack(all_pos).astype(np.float32)
        colors = _hsv_palette(
            np.concatenate(all_col_t),
            0,
            0.0,
            SNOW_PALETTE,
        )
        alpha = np.clip(np.concatenate(all_alpha), 0.12, 0.75).astype(np.float32)
        self._upload_and_draw(pos, colors, alpha, moderngl.LINES)

    def _init_tree_baubles(self, n: int = 2400) -> None:
        self._tb_n = n
        self._tb_x = np.zeros(n, dtype=np.float32)
        self._tb_y = np.zeros(n, dtype=np.float32)
        self._tb_vx = np.zeros(n, dtype=np.float32)
        self._tb_vy = np.zeros(n, dtype=np.float32)
        self._tb_age = np.ones(n, dtype=np.float32)
        self._tb_rgb = np.ones((n, 3), dtype=np.float32)
        self._tb_last_burst = 0.0

    def _init_tree_bg_snow(self, n: int = 1400) -> None:
        self._tbs_n = n
        self._tbs_x = self._rng.uniform(-2.0, 2.0, n).astype(np.float32)
        self._tbs_y = self._rng.uniform(-1.15, 1.15, n).astype(np.float32)
        self._tbs_theta = self._rng.uniform(0.0, 2.0 * np.pi, n).astype(np.float32)
        self._tbs_speed = self._rng.uniform(0.04, 0.14, n).astype(np.float32)
        self._tbs_col = self._rng.uniform(0.0, 1.0, n).astype(np.float32)

    def _draw_spiral_tree(self, dt: float, f: AudioFeatures) -> None:
        aspect = self.width / max(self.height, 1)

        # Background binary-style snow particles drifting in all directions
        s_px = self._tbs_x.copy()
        s_py = self._tbs_y.copy()
        curl = self._rng.normal(0.0, 0.08 + f.high * 0.12, self._tbs_n).astype(np.float32)
        self._tbs_theta += curl * (dt * 60.0) * 0.25
        spd = self._tbs_speed * (0.7 + f.energy * 0.6) * dt
        self._tbs_x += np.cos(self._tbs_theta) * spd * aspect * 0.8
        self._tbs_y += np.sin(self._tbs_theta) * spd

        # Wrap smoothly across edges without drawing wrap-around lines
        wrapped = (np.abs(self._tbs_x) > aspect * 1.15) | (np.abs(self._tbs_y) > 1.15)
        if np.any(wrapped):
            wc = int(np.sum(wrapped))
            self._tbs_x[wrapped] = self._rng.uniform(-aspect * 1.1, aspect * 1.1, wc).astype(
                np.float32
            )
            self._tbs_y[wrapped] = self._rng.uniform(-1.1, 1.1, wc).astype(np.float32)
            s_px[wrapped] = self._tbs_x[wrapped]
            s_py[wrapped] = self._tbs_y[wrapped]

        s_pos = np.empty((self._tbs_n * 2, 2), dtype=np.float32)
        s_pos[0::2, 0] = s_px
        s_pos[0::2, 1] = s_py
        s_pos[1::2, 0] = self._tbs_x
        s_pos[1::2, 1] = self._tbs_y
        s_colors = _hsv_palette(
            np.repeat(self._tbs_col, 2),
            0,
            0.0,
            SNOW_PALETTE,
        )
        s_alpha = np.full(
            self._tbs_n * 2, 0.24 + f.high * 0.18 + f.beat * 0.08, dtype=np.float32
        )
        self._upload_and_draw(s_pos, s_colors, s_alpha, moderngl.LINES)

        n = 1400
        p = self._phase * 0.25
        u = np.linspace(0.0, 1.0, n, dtype=np.float32)  # 0 = base, 1 = star tip

        # Double-helix conical tree: green body with white snow accents, red top
        turns = 7.5
        for strand in range(2):
            ang = u * turns * 2.0 * np.pi + p * 0.7 + strand * np.pi
            radius = (1.0 - u) * (0.85 + f.bass * 0.14)
            y_3d = -0.92 + u * 1.84
            x_3d = radius * np.cos(ang)
            z_3d = radius * np.sin(ang)

            cam_z = 2.55
            depth = np.maximum(cam_z + z_3d, 0.7)
            proj = 2.15 / depth
            pos = np.column_stack((x_3d * proj, y_3d * proj)).astype(np.float32)

            # Tree colors: green body + white snowy highlights + red tip
            colors = np.empty((n, 3), dtype=np.float32)
            green = np.array([0.08, 0.78, 0.28], dtype=np.float32)
            white_col = np.array([0.95, 0.97, 1.00], dtype=np.float32)
            red = np.array([0.96, 0.14, 0.18], dtype=np.float32)

            snow_mix = (0.5 + 0.5 * np.sin(u * 28.0 + strand * 2.1)) ** 4
            body_col = green[None, :] * (1.0 - snow_mix[:, None] * 0.85) + white_col[None, :] * (snow_mix[:, None] * 0.85)
            red_blend = np.clip((u - 0.80) / 0.14, 0.0, 1.0)[:, None]
            colors = body_col * (1.0 - red_blend) + red[None, :] * red_blend

            alpha = np.clip((0.22 + f.energy * 0.16) * (2.6 / depth), 0.08, 0.44).astype(
                np.float32
            )
            self._upload_and_draw(pos, colors, alpha, moderngl.LINE_STRIP)

            # Audio-lit ornaments/lights along the spiral mapped to 64-bin FFT spectrum
            orn_idx = np.arange(0, n, 14)
            spec_idx = np.clip((u[orn_idx] * (len(f.spectrum) - 1)).astype(np.int32), 0, len(f.spectrum) - 1)
            orn_glow = f.spectrum[spec_idx]
            orn_alpha = np.clip(0.14 + orn_glow * 0.45 + f.beat * 0.15, 0.05, 0.65).astype(np.float32)
            self._upload_and_draw(
                pos[orn_idx],
                colors[orn_idx],
                orn_alpha,
                moderngl.POINTS,
                point_size=3.5 + f.beat * 2.5,
                is_points=True,
            )

        # Multi-colored firework bursts along the tree (calmly glowing, 5-10 active at once)
        now = time.monotonic()
        if (f.beat > 0.45 and now - self._tb_last_burst > 0.45) or (
            now - self._tb_last_burst > 0.75
        ):
            dead_idx = np.where(self._tb_age >= 0.90)[0]
            num_bursts = 3 if len(dead_idx) > 1200 else 2
            offset = 0
            for _ in range(num_bursts):
                burst_count = min(len(dead_idx) - offset, 110)
                if burst_count < 24:
                    break
                sel = dead_idx[offset : offset + burst_count]
                offset += burst_count

                u_spot = float(self._rng.uniform(0.05, 0.93))
                ang_spot = float(self._rng.uniform(0.0, 2.0 * np.pi))
                rad_spot = (1.0 - u_spot) * (0.85 + f.bass * 0.14)
                x_3d = rad_spot * math.cos(ang_spot)
                z_3d = rad_spot * math.sin(ang_spot)
                y_3d = -0.92 + u_spot * 1.84
                proj = 2.15 / max(2.55 + z_3d, 0.7)
                cx, cy = x_3d * proj, y_3d * proj

                b_ang = self._rng.uniform(0.0, 2.0 * np.pi, burst_count).astype(np.float32)
                b_spd = self._rng.uniform(0.045, 0.14 + f.high * 0.045, burst_count).astype(
                    np.float32
                )
                rgb = np.array(self._hue_to_rgb(float(self._rng.random())), dtype=np.float32)
                self._tb_x[sel] = cx
                self._tb_y[sel] = cy
                self._tb_vx[sel] = np.cos(b_ang) * b_spd
                self._tb_vy[sel] = np.sin(b_ang) * b_spd
                self._tb_age[sel] = 0.0
                self._tb_rgb[sel] = rgb
            self._tb_last_burst = now

        active = self._tb_age < 1.0
        if np.any(active):
            px = self._tb_x[active].copy()
            py = self._tb_y[active].copy()
            self._tb_vx[active] *= 0.97
            self._tb_vy[active] = self._tb_vy[active] * 0.97 - 0.012 * dt
            self._tb_x[active] += self._tb_vx[active] * dt
            self._tb_y[active] += self._tb_vy[active] * dt
            self._tb_age[active] += dt * 0.14

            pos = np.empty((len(px) * 2, 2), dtype=np.float32)
            pos[0::2, 0] = px
            pos[0::2, 1] = py
            pos[1::2, 0] = self._tb_x[active]
            pos[1::2, 1] = self._tb_y[active]

            colors = np.repeat(self._tb_rgb[active], 2, axis=0)
            fade = (1.0 - self._tb_age[active]) * (0.55 + f.energy * 0.25)
            alpha = np.repeat(np.clip(fade, 0.0, 0.80).astype(np.float32), 2)
            self._upload_and_draw(pos, colors, alpha, moderngl.LINES)

    def _init_fireworks(self, n: int = 6000) -> None:
        self._fw_n = n
        self._fw_x = np.zeros(n, dtype=np.float32)
        self._fw_y = np.zeros(n, dtype=np.float32)
        self._fw_vx = np.zeros(n, dtype=np.float32)
        self._fw_vy = np.zeros(n, dtype=np.float32)
        self._fw_age = np.ones(n, dtype=np.float32)  # start ready to burst
        self._fw_rgb = np.ones((n, 3), dtype=np.float32)
        self._fw_last_burst = 0.0

    @staticmethod
    def _hue_to_rgb(hue: float) -> tuple[float, float, float]:
        h = (hue % 1.0) * 6.0
        i = int(h)
        f = h - i
        q = 1.0 - f
        if i == 0:
            return (1.0, 0.25 + 0.75 * f, 0.25)
        if i == 1:
            return (0.25 + 0.75 * q, 1.0, 0.25)
        if i == 2:
            return (0.25, 1.0, 0.25 + 0.75 * f)
        if i == 3:
            return (0.25, 0.25 + 0.75 * q, 1.0)
        if i == 4:
            return (0.25 + 0.75 * f, 0.25, 1.0)
        return (1.0, 0.25, 0.25 + 0.75 * q)

    def _draw_fireworks(self, dt: float, f: AudioFeatures) -> None:
        aspect = self.width / max(self.height, 1)
        now = time.monotonic()

        # Trigger 2-3 simultaneous fireworks of varied shapes and colors
        if (f.beat > 0.38 and now - self._fw_last_burst > 0.16) or (
            now - self._fw_last_burst > 0.50
        ):
            dead_idx = np.where(self._fw_age >= 0.90)[0]
            num_bursts = 2 if f.beat > 0.5 else 1
            if len(dead_idx) > 700:
                num_bursts = max(num_bursts, 2)
            offset = 0
            for _ in range(num_bursts):
                burst_count = min(len(dead_idx) - offset, 260)
                if burst_count < 40:
                    break
                sel = dead_idx[offset : offset + burst_count]
                offset += burst_count

                cx = float(self._rng.uniform(-aspect * 0.85, aspect * 0.85))
                cy = float(self._rng.uniform(-0.45, 0.78))
                shape = int(self._rng.integers(0, 4))
                base_hue = float(self._rng.random())
                rgb1 = np.array(self._hue_to_rgb(base_hue), dtype=np.float32)
                rgb2 = np.array(self._hue_to_rgb((base_hue + 0.42) % 1.0), dtype=np.float32)

                if shape == 0:
                    # Classic spherical chrysanthemum
                    ang = self._rng.uniform(0.0, 2.0 * np.pi, burst_count).astype(np.float32)
                    spd = self._rng.uniform(0.18, 0.68 + f.bass * 0.35, burst_count).astype(np.float32)
                    cols = np.tile(rgb1, (burst_count, 1))
                elif shape == 1:
                    # Crisp expanding ring
                    ang = np.linspace(0.0, 2.0 * np.pi, burst_count, endpoint=False, dtype=np.float32)
                    ang += self._rng.normal(0.0, 0.03, burst_count).astype(np.float32)
                    spd = self._rng.uniform(0.48, 0.56 + f.bass * 0.25, burst_count).astype(np.float32)
                    cols = np.tile(rgb1, (burst_count, 1))
                elif shape == 2:
                    # Star / crossette with 6 or 8 concentrated rays
                    spokes = 6 if self._rng.random() < 0.5 else 8
                    spoke_ids = self._rng.integers(0, spokes, burst_count)
                    ang = (spoke_ids * (2.0 * np.pi / spokes) + self._rng.normal(0.0, 0.06, burst_count)).astype(np.float32)
                    spd = self._rng.uniform(0.22, 0.78 + f.bass * 0.30, burst_count).astype(np.float32)
                    cols = np.tile(rgb1, (burst_count, 1))
                else:
                    # Two-tone double peony (outer + inner contrasting ring)
                    ang = self._rng.uniform(0.0, 2.0 * np.pi, burst_count).astype(np.float32)
                    half = burst_count // 2
                    spd = np.empty(burst_count, dtype=np.float32)
                    spd[:half] = self._rng.uniform(0.45, 0.72 + f.bass * 0.30, half).astype(np.float32)
                    spd[half:] = self._rng.uniform(0.16, 0.34, burst_count - half).astype(np.float32)
                    cols = np.empty((burst_count, 3), dtype=np.float32)
                    cols[:half] = rgb1
                    cols[half:] = rgb2

                self._fw_x[sel] = cx
                self._fw_y[sel] = cy
                self._fw_vx[sel] = np.cos(ang) * spd
                self._fw_vy[sel] = np.sin(ang) * spd
                self._fw_age[sel] = 0.0
                self._fw_rgb[sel] = cols

            self._fw_last_burst = now

        active = self._fw_age < 1.0
        if not np.any(active):
            return

        px = self._fw_x[active].copy()
        py = self._fw_y[active].copy()

        # Air drag + gentle gravity
        self._fw_vx[active] *= 0.975
        self._fw_vy[active] = self._fw_vy[active] * 0.975 - 0.16 * dt
        self._fw_x[active] += self._fw_vx[active] * dt * aspect * 0.85
        self._fw_y[active] += self._fw_vy[active] * dt
        self._fw_age[active] += dt * 0.44

        pos = np.empty((len(px) * 2, 2), dtype=np.float32)
        pos[0::2, 0] = px
        pos[0::2, 1] = py
        pos[1::2, 0] = self._fw_x[active]
        pos[1::2, 1] = self._fw_y[active]

        colors = np.repeat(self._fw_rgb[active], 2, axis=0)
        fade = (1.0 - self._fw_age[active]) * (0.32 + f.energy * 0.18)
        alpha = np.repeat(np.clip(fade, 0.0, 0.50).astype(np.float32), 2)
        self._upload_and_draw(pos, colors, alpha, moderngl.LINES)

    def _init_snowfall(self, n: int = 2400) -> None:
        self._sn_n = n
        self._sn_x = self._rng.uniform(-2.0, 2.0, n).astype(np.float32)
        self._sn_y = self._rng.uniform(-1.1, 1.1, n).astype(np.float32)
        self._sn_z = self._rng.uniform(0.35, 1.0, n).astype(np.float32)  # depth layer
        self._sn_seed = self._rng.uniform(0.0, 2.0 * np.pi, n).astype(np.float32)
        self._sn_col = self._rng.uniform(0.0, 1.0, n).astype(np.float32)

    def _draw_snowfall(self, dt: float, f: AudioFeatures) -> None:
        n = self._sn_n
        aspect = self.width / max(self.height, 1)
        p = self._phase * 0.35

        wind = 0.08 * math.sin(p * 0.45) + (f.mid - 0.2) * 0.10
        sway = 0.05 * np.sin(self._sn_y * 3.0 + self._sn_seed + p)
        self._sn_x += (wind + sway) * self._sn_z * dt
        self._sn_y -= (0.14 + f.bass * 0.12) * self._sn_z * dt

        # Wrap around screen edges smoothly
        wrap_y = self._sn_y < -1.12
        if np.any(wrap_y):
            self._sn_y[wrap_y] = 1.12
            self._sn_x[wrap_y] = self._rng.uniform(
                -aspect * 1.1, aspect * 1.1, int(np.sum(wrap_y))
            ).astype(np.float32)

        self._sn_x = np.where(self._sn_x > aspect * 1.15, -aspect * 1.15, self._sn_x)
        self._sn_x = np.where(self._sn_x < -aspect * 1.15, aspect * 1.15, self._sn_x)

        pos = np.column_stack((self._sn_x, self._sn_y)).astype(np.float32)
        colors = _hsv_palette(self._sn_col, 0, 0.0, SNOW_PALETTE)
        alpha = np.clip(self._sn_z * (0.28 + f.high * 0.22 + f.beat * 0.10), 0.08, 0.62).astype(
            np.float32
        )

        # Draw 3 distinct size tiers (tiny distant, medium, and larger foreground flakes)
        tiers = (
            (self._sn_z < 0.55, 1.8 + f.beat * 0.7),
            ((self._sn_z >= 0.55) & (self._sn_z < 0.80), 3.8 + f.beat * 1.2),
            (self._sn_z >= 0.80, 6.8 + f.beat * 1.8),
        )
        for mask, pt_size in tiers:
            if np.any(mask):
                self._upload_and_draw(
                    pos[mask],
                    colors[mask],
                    alpha[mask],
                    moderngl.POINTS,
                    point_size=pt_size,
                    is_points=True,
                )

    def _init_shooting_stars(self, star_count: int = 420, meteor_count: int = 16) -> None:
        # Twinkling background night sky stars
        self._ss_star_n = star_count
        self._ss_sx = self._rng.uniform(-1.9, 1.9, star_count).astype(np.float32)
        self._ss_sy = self._rng.uniform(-1.05, 1.05, star_count).astype(np.float32)
        self._ss_sphase = self._rng.uniform(0.0, 2.0 * np.pi, star_count).astype(np.float32)
        self._ss_scol = self._rng.uniform(0.0, 1.0, star_count).astype(np.float32)

        # Shooting star meteors
        self._ss_m_n = meteor_count
        self._ss_mx = np.zeros(meteor_count, dtype=np.float32)
        self._ss_my = np.zeros(meteor_count, dtype=np.float32)
        self._ss_mvx = np.zeros(meteor_count, dtype=np.float32)
        self._ss_mvy = np.zeros(meteor_count, dtype=np.float32)
        self._ss_mage = np.ones(meteor_count, dtype=np.float32)
        self._ss_mlife = np.ones(meteor_count, dtype=np.float32)
        self._ss_mcol = np.zeros(meteor_count, dtype=np.float32)
        self._ss_last_spawn = 0.0

    def _draw_shooting_stars(self, dt: float, f: AudioFeatures) -> None:
        aspect = self.width / max(self.height, 1)
        now = time.monotonic()

        # 1. Draw gently twinkling background stars
        star_pos = np.column_stack((self._ss_sx * max(aspect * 0.65, 1.0), self._ss_sy)).astype(
            np.float32
        )
        twinkle = 0.5 + 0.5 * np.sin(now * 2.2 + self._ss_sphase)
        star_alpha = np.clip(
            (0.08 + 0.20 * twinkle) * (0.7 + f.high * 0.6 + f.beat * 0.3), 0.04, 0.55
        ).astype(np.float32)
        star_colors = _hsv_palette(self._ss_scol, 0, 0.0, SNOW_PALETTE)
        self._upload_and_draw(
            star_pos,
            star_colors,
            star_alpha,
            moderngl.POINTS,
            point_size=2.0 + f.high * 1.2,
            is_points=True,
        )

        # 2. Spawn new shooting stars on beat or every ~0.45s
        if (f.beat > 0.42 and now - self._ss_last_spawn > 0.16) or (
            now - self._ss_last_spawn > 0.45
        ):
            inactive = np.where(self._ss_mage >= 1.0)[0]
            if len(inactive) > 0:
                idx = int(inactive[0])
                # Enter from upper or upper-side sky and streak diagonally downward
                from_left = bool(self._rng.random() < 0.5)
                self._ss_mx[idx] = float(
                    self._rng.uniform(-aspect * 1.1, aspect * 0.6)
                    if from_left
                    else self._rng.uniform(-aspect * 0.6, aspect * 1.1)
                )
                self._ss_my[idx] = float(self._rng.uniform(0.25, 1.15))
                ang = float(
                    self._rng.uniform(-0.75, -0.25)
                    if from_left
                    else self._rng.uniform(-math.pi + 0.25, -math.pi + 0.75)
                )
                spd = float(self._rng.uniform(0.95, 1.85 + f.bass * 0.75))
                self._ss_mvx[idx] = math.cos(ang) * spd * aspect * 0.8
                self._ss_mvy[idx] = math.sin(ang) * spd
                self._ss_mage[idx] = 0.0
                self._ss_mlife[idx] = float(self._rng.uniform(0.75, 1.35))
                self._ss_mcol[idx] = float(self._rng.random())
                self._ss_last_spawn = now

        # 3. Advance and render shooting stars with glowing comet tails
        active = self._ss_mage < 1.0
        if not np.any(active):
            return

        self._ss_mx[active] += self._ss_mvx[active] * dt
        self._ss_my[active] += self._ss_mvy[active] * dt
        self._ss_mage[active] += dt / self._ss_mlife[active]

        trail_segs = 14
        all_pos = []
        all_col = []
        all_alpha = []
        head_pos = []
        head_col = []
        head_alpha = []

        for idx in np.where(active)[0]:
            hx, hy = float(self._ss_mx[idx]), float(self._ss_my[idx])
            vx, vy = float(self._ss_mvx[idx]), float(self._ss_mvy[idx])
            age = float(self._ss_mage[idx])
            env = math.sin(min(age, 1.0) * math.pi)  # smooth fade in and out

            # Tail stretches behind head along velocity vector
            tail_len = 0.24
            for s in range(trail_segs):
                t0 = (s / trail_segs) * tail_len
                t1 = ((s + 1) / trail_segs) * tail_len
                all_pos.append((hx - vx * t0, hy - vy * t0))
                all_pos.append((hx - vx * t1, hy - vy * t1))

                seg_fade = (1.0 - s / trail_segs) ** 1.6 * env * (0.55 + f.energy * 0.25)
                all_alpha.append(seg_fade)
                all_alpha.append(seg_fade * 0.85)
                ct = float(self._ss_mcol[idx])
                all_col.append(ct)
                all_col.append(ct)

            head_pos.append((hx, hy))
            head_col.append(float(self._ss_mcol[idx]))
            head_alpha.append(min(0.85, env * (0.65 + f.beat * 0.25)))

        if all_pos:
            pos = np.array(all_pos, dtype=np.float32)
            colors = _hsv_palette(
                np.array(all_col, dtype=np.float32), 0, 0.0, SNOW_PALETTE
            )
            alpha = np.clip(np.array(all_alpha, dtype=np.float32), 0.0, 0.80)
            self._upload_and_draw(pos, colors, alpha, moderngl.LINES)

        if head_pos:
            h_pos = np.array(head_pos, dtype=np.float32)
            h_cols = np.ones((len(head_pos), 3), dtype=np.float32)
            h_alpha = np.array(head_alpha, dtype=np.float32)
            self._upload_and_draw(
                h_pos,
                h_cols,
                h_alpha,
                moderngl.POINTS,
                point_size=4.5 + f.beat * 2.5,
                is_points=True,
            )
