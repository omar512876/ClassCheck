"""Regenerate pwa_icons.py from the exact brand logo (static/img/logo-mark.svg).

The PNG icons are embedded as base64 in pwa_icons.py and served by the pwa
blueprint, so the repository keeps a single source of truth for the artwork:
the SVG. Never redraw or recolor the logo here -- this script only rasterizes
it onto the brand paper background (#FFF8E8).

Dev-only dependency (not in requirements.txt, never needed at runtime):
    pip install cairosvg Pillow
Then:
    python scripts/generate_pwa_icons.py
"""
import base64
import io
from pathlib import Path

import cairosvg
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
LOGO_SVG = ROOT / "static" / "img" / "logo-mark.svg"
OUTPUT = ROOT / "pwa_icons.py"
PAPER = (255, 248, 232, 255)  # #FFF8E8

# filename -> (canvas px, logo px). The maskable and Apple icons keep the
# artwork inside the central 80% so platform masks never crop the apple.
ICONS = {
    "icon-192.png": (192, 192),
    "icon-512.png": (512, 512),
    "maskable-512.png": (512, 410),
    "apple-touch-icon.png": (180, 144),
}


def render_logo(svg_bytes, size):
    png = cairosvg.svg2png(bytestring=svg_bytes, output_width=size, output_height=size)
    return Image.open(io.BytesIO(png)).convert("RGBA")


def compose(svg_bytes, canvas, logo_px):
    image = Image.new("RGBA", (canvas, canvas), PAPER)
    offset = (canvas - logo_px) // 2
    image.alpha_composite(render_logo(svg_bytes, logo_px), (offset, offset))
    # Flat brand artwork: a 128-colour palette keeps the embedded data small
    # without visible change.
    return image.convert("RGB").quantize(colors=128, method=Image.MEDIANCUT)


def main():
    svg_bytes = LOGO_SVG.read_bytes()
    lines = [
        '"""PWA icon PNGs, base64-embedded. GENERATED FILE -- do not edit by hand.',
        "",
        "Source artwork: static/img/logo-mark.svg (exact brand logo, rasterized",
        "onto the #FFF8E8 paper background). Regenerate with:",
        "    pip install cairosvg Pillow   # dev-only, not a runtime dependency",
        "    python scripts/generate_pwa_icons.py",
        '"""',
        "",
        "ICON_PNG_B64 = {",
    ]
    for filename, (canvas, logo_px) in ICONS.items():
        buffer = io.BytesIO()
        compose(svg_bytes, canvas, logo_px).save(buffer, format="PNG", optimize=True)
        encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
        lines.append(f'    "{filename}": (')
        for start in range(0, len(encoded), 76):
            lines.append(f'        "{encoded[start:start + 76]}"')
        lines.append("    ),")
    lines.append("}")
    lines.append("")
    OUTPUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {OUTPUT} ({OUTPUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
