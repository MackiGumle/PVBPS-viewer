"""Small shared drawing helpers: glow and soft-disc textures, the star shape, and the rule that
sizes things in "typical houses" with a pixel clamp."""

from __future__ import annotations

import math

import arcade
import numpy as np
from PIL import Image


def on_screen(houses: float, unit: float, zoom: float, limits: tuple[float, float]) -> float:
    """`houses` typical houses in screen pixels at `zoom`, clamped to `limits`."""
    lo, hi = limits
    return min(max(houses * unit * zoom, lo), hi)


def _disc(size: int) -> np.ndarray:
    r = np.linspace(-1.0, 1.0, size)
    return np.sqrt(r[None, :] ** 2 + r[:, None] ** 2)


def glow_texture(size: int = 64) -> arcade.Texture:
    """A white radial glow; sprites tint it with their colour. Premultiplied alpha: additive
    blending adds the RGB as-is, so the RGB itself must fade out with distance."""
    d = _disc(size)
    core = np.clip(1.0 - d / 0.22, 0.0, 1.0) ** 0.5
    halo = np.exp(-(d / 0.42) ** 2) * 0.75
    a = np.clip(np.maximum(core, halo), 0.0, 1.0)
    a[d >= 1.0] = 0.0
    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    rgba[..., :3] = (a * 255).astype(np.uint8)[..., None]
    rgba[..., 3] = (a * 255).astype(np.uint8)
    return arcade.Texture(Image.fromarray(rgba, "RGBA"), hash="snowglobe-bulb-glow-pm")


def soft_disc(rgb: tuple[int, int, int], opacity: float, power: float, name: str, size: int = 64) -> arcade.Texture:
    """A disc fading to transparent at its rim (normal blending): shadows, smoke."""
    a = np.clip(1.0 - _disc(size), 0.0, 1.0) ** power * opacity
    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    rgba[..., :3] = rgb
    rgba[..., 3] = (a * 255).astype(np.uint8)
    return arcade.Texture(Image.fromarray(rgba, "RGBA"), hash=f"snowglobe-{name}")


def star_points(cx: float, cy: float, r_out: float, r_in: float, angle: float) -> list[tuple[float, float]]:
    pts = []
    for k in range(10):
        r = r_out if k % 2 == 0 else r_in
        a = angle + math.pi / 2 + k * math.pi / 5
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts
