"""Official Fonekstra Concept C icon renderer (PIL Image, .png, .ico) for tray and installers."""

from __future__ import annotations

import math
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL import Image


def _draw_capsule(
    draw: object,
    p0: tuple[float, float],
    p1: tuple[float, float],
    radius: float,
    fill: tuple[int, int, int, int],
) -> None:
    """Draw an anti-aliased angled rounded-cap bar between *p0* and *p1*."""
    x0, y0 = p0
    x1, y1 = p1
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return
    nx, ny = -dy / length * radius, dx / length * radius
    poly = [
        (x0 + nx, y0 + ny),
        (x1 + nx, y1 + ny),
        (x1 - nx, y1 - ny),
        (x0 - nx, y0 - ny),
    ]
    draw.polygon(poly, fill=fill)  # type: ignore[attr-defined]
    draw.ellipse([x0 - radius, y0 - radius, x0 + radius, y0 + radius], fill=fill)  # type: ignore[attr-defined]
    draw.ellipse([x1 - radius, y1 - radius, x1 + radius, y1 + radius], fill=fill)  # type: ignore[attr-defined]


def _draw_four_point_spark(
    draw: object,
    cx: float,
    cy: float,
    outer_r: float,
    inner_r: float,
    fill: tuple[int, int, int, int],
) -> None:
    """Draw a smooth 4-point AI star diamond using sampled cubic curves."""
    pts: list[tuple[float, float]] = []
    steps = 12
    # 4 quadrants around (cx, cy) with gentle pinched inner corners
    tips = [
        (cx, cy - outer_r),
        (cx + outer_r, cy),
        (cx, cy + outer_r),
        (cx - outer_r, cy),
    ]
    controls = [
        (cx + inner_r * 0.45, cy - inner_r * 0.45),
        (cx + inner_r * 0.45, cy + inner_r * 0.45),
        (cx - inner_r * 0.45, cy + inner_r * 0.45),
        (cx - inner_r * 0.45, cy - inner_r * 0.45),
    ]
    for i in range(4):
        p0 = tips[i]
        pc = controls[i]
        p2 = tips[(i + 1) % 4]
        for k in range(steps):
            t = k / steps
            mt = 1.0 - t
            x = mt * mt * p0[0] + 2 * mt * t * pc[0] + t * t * p2[0]
            y = mt * mt * p0[1] + 2 * mt * t * pc[1] + t * t * p2[1]
            pts.append((x, y))
    draw.polygon(pts, fill=fill)  # type: ignore[attr-defined]


def build_tray_image(size: int = 128) -> Image.Image:
    """Render Concept C: frosted alabaster squircle, folded pine-teal/mint F, indigo AI spark."""
    from PIL import Image, ImageDraw

    # 4x supersampling for razor-sharp vector-like curves at every resolution (16px..256px)
    s = max(256, int(size) * 4)
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    def pt(x_pct: float, y_pct: float) -> tuple[float, float]:
        return (s * x_pct / 100.0, s * y_pct / 100.0)

    # Frosted alabaster squircle tile (#f8fafc with crisp light slate border)
    pad = s * 0.04
    radius = s * 0.24
    border_w = max(3, int(s * 0.024))
    draw.rounded_rectangle(
        [pad, pad, s - pad, s - pad],
        radius=radius,
        fill=(248, 250, 252, 255),
        outline=(214, 224, 235, 255),
        width=border_w,
    )

    bar_r = s * 0.058

    # 1. Top arm (vibrant mint-teal rising upward-right)
    _draw_capsule(draw, pt(36, 43), pt(60, 30), bar_r, (16, 185, 129, 255))
    # Subtle deeper teal upper-right tip fold
    _draw_capsule(draw, pt(48, 36.5), pt(60, 30), bar_r * 0.98, (13, 148, 136, 255))

    # 2. Main angled stem (deep pine-teal #0f766e)
    _draw_capsule(draw, pt(36, 43), pt(50, 73), bar_r, (15, 118, 110, 255))

    # 3. Middle crossing arm (emerald-mint ribbon interlocking across stem)
    _draw_capsule(draw, pt(33, 63), pt(62, 48), bar_r * 0.96, (16, 185, 129, 255))
    # Crisp ribbon fold highlight facet at the overlap
    draw.polygon(
        [pt(41, 53.5), pt(51.5, 48), pt(47.2, 58.6), pt(39.4, 62.6)],
        fill=(52, 211, 153, 215),
    )

    # 4. Luminous indigo-violet 4-point AI spark in upper-right negative space
    _draw_four_point_spark(
        draw,
        cx=s * 0.74,
        cy=s * 0.28,
        outer_r=s * 0.088,
        inner_r=s * 0.042,
        fill=(99, 102, 241, 255),
    )

    return img.resize((size, size), Image.Resampling.LANCZOS)


def ensure_icon_files(target_dir: Path) -> dict[str, Path]:
    """Generate and persist ``fonekstra.png`` and ``fonekstra.ico`` inside *target_dir*."""
    target_dir.mkdir(parents=True, exist_ok=True)
    png_path = target_dir / "fonekstra.png"
    ico_path = target_dir / "fonekstra.ico"

    img_256 = build_tray_image(256)
    img_256.save(png_path, format="PNG")
    img_256.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    return {"png": png_path, "ico": ico_path}
