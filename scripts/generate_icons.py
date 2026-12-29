"""Generate original multi-resolution geometric office icons for LookBusy Reader.

All icons are procedurally drawn with Pillow (zero external assets, zero trademarks).
Outputs both 256x256 PNG and multi-size ICO into assets/icons/.
"""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw

ROOT_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT_DIR / "assets" / "icons"

CANVAS = 1024  # 4x supersampling for crisp 256px and downscaled ICO sizes
ICON_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (256, 256)]
WHITE = (255, 255, 255, 255)


def _rounded_bg(color: tuple[int, int, int, int], radius: int = 210) -> Image.Image:
    img = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad = 32
    draw.rounded_rectangle(
        (pad, pad, CANVAS - pad, CANVAS - pad),
        radius=radius,
        fill=color,
    )
    return img


def _render_app_icon() -> Image.Image:
    """Calm slate-blue rounded square + minimalist white page with reading lines."""
    img = _rounded_bg((43, 92, 143, 255))
    d = ImageDraw.Draw(img)

    # Outer minimalist page outline
    d.rounded_rectangle((256, 200, 768, 824), radius=52, outline=WHITE, width=48)
    # Minimalist reading lines
    for y, x_end in ((368, 668), (488, 668), (608, 560)):
        d.line((356, y, x_end, y), fill=WHITE, width=46, joint="curve")
        d.ellipse((333, y - 23, 379, y + 23), fill=WHITE)
        d.ellipse((x_end - 23, y - 23, x_end + 23, y + 23), fill=WHITE)
    return img


def _render_mail_icon() -> Image.Image:
    """Classic blue rounded square + minimalist white envelope outline."""
    img = _rounded_bg((15, 108, 189, 255))
    d = ImageDraw.Draw(img)

    d.rounded_rectangle((196, 292, 828, 732), radius=52, outline=WHITE, width=54)
    # Envelope flap V
    pts = [(216, 326), (512, 548), (808, 326)]
    d.line(pts, fill=WHITE, width=54, joint="curve")
    d.ellipse((485, 521, 539, 575), fill=WHITE)
    return img


def _render_docs_icon() -> Image.Image:
    """Tech blue rounded square + minimalist white folded-corner document lines."""
    img = _rounded_bg((51, 112, 255, 255))
    d = ImageDraw.Draw(img)

    # Document silhouette with top-right folded corner
    x0, y0, x1, y1 = 264, 196, 760, 828
    fold = 152
    outline_pts = [
        (x0, y0),
        (x1 - fold, y0),
        (x1, y0 + fold),
        (x1, y1),
        (x0, y1),
    ]
    # Close polygon cleanly with rounded corners on every vertex
    d.line(outline_pts + [outline_pts[0]], fill=WHITE, width=48, joint="curve")
    for vx, vy in outline_pts:
        d.ellipse((vx - 24, vy - 24, vx + 24, vy + 24), fill=WHITE)
    # Fold crease
    d.line(
        [(x1 - fold, y0), (x1 - fold, y0 + fold), (x1, y0 + fold)],
        fill=WHITE,
        width=40,
        joint="curve",
    )
    d.ellipse((x1 - fold - 20, y0 + fold - 20, x1 - fold + 20, y0 + fold + 20), fill=WHITE)
    # Interior text lines
    for y, x_end in ((456, 656), (570, 656), (684, 548)):
        d.line((364, y, x_end, y), fill=WHITE, width=44)
        d.ellipse((342, y - 22, 386, y + 22), fill=WHITE)
        d.ellipse((x_end - 22, y - 22, x_end + 22, y + 22), fill=WHITE)
    return img


def _render_writer_icon() -> Image.Image:
    """Warm brick-red rounded square + minimalist white A4 page with header/text lines (no W)."""
    img = _rounded_bg((200, 75, 49, 255))
    d = ImageDraw.Draw(img)

    # White A4 page body outline
    d.rounded_rectangle((248, 196, 776, 828), radius=48, outline=WHITE, width=48)
    # Header block bar (solid subtle white band)
    d.rounded_rectangle((344, 304, 680, 396), radius=20, fill=WHITE)
    # Body paragraph lines
    for y, x_end in ((496, 672), (596, 672), (696, 560)):
        d.line((352, y, x_end, y), fill=WHITE, width=42)
        d.ellipse((331, y - 21, 373, y + 21), fill=WHITE)
        d.ellipse((x_end - 21, y - 21, x_end + 21, y + 21), fill=WHITE)
    return img


def _render_mono_dark_icon() -> Image.Image:
    """Minimalist matte-black rounded square + crisp soft-white editorial reading lines."""
    img = _rounded_bg((20, 20, 20, 255))
    d = ImageDraw.Draw(img)
    fg = (242, 242, 238, 255)
    d.rounded_rectangle((32, 32, CANVAS - 32, CANVAS - 32), radius=210, outline=(68, 68, 66, 255), width=22)
    # Clean editorial title bar + three reading lines
    d.rounded_rectangle((260, 290, 560, 360), radius=22, fill=fg)
    for y, x_end in ((470, 764), (586, 764), (702, 620)):
        d.line((282, y, x_end - 22, y), fill=fg, width=48)
        d.ellipse((258, y - 24, 306, y + 24), fill=fg)
        d.ellipse((x_end - 46, y - 24, x_end + 2, y + 24), fill=fg)
    return img


def _render_mono_light_icon() -> Image.Image:
    """Minimalist off-white rounded square + dark charcoal border and editorial reading lines."""
    img = _rounded_bg((247, 247, 244, 255))
    d = ImageDraw.Draw(img)
    ink = (28, 28, 26, 255)
    d.rounded_rectangle((32, 32, CANVAS - 32, CANVAS - 32), radius=210, outline=ink, width=42)
    d.rounded_rectangle((260, 290, 560, 360), radius=22, fill=ink)
    for y, x_end in ((470, 764), (586, 764), (702, 620)):
        d.line((282, y, x_end - 22, y), fill=ink, width=48)
        d.ellipse((258, y - 24, 306, y + 24), fill=ink)
        d.ellipse((x_end - 46, y - 24, x_end + 2, y + 24), fill=ink)
    return img


def _save_pair(img_hi: Image.Image, stem: str) -> None:
    png_256 = img_hi.resize((256, 256), Image.Resampling.LANCZOS)
    png_path = OUT_DIR / f"{stem}.png"
    ico_path = OUT_DIR / f"{stem}.ico"
    png_256.save(png_path, format="PNG")
    # Save multi-size ICO using highest-resolution source image for best downsampling
    img_hi.save(ico_path, format="ICO", sizes=ICON_SIZES)
    print(f"Generated {png_path.name} ({png_path.stat().st_size} B) & {ico_path.name} ({ico_path.stat().st_size} B)")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    _save_pair(_render_app_icon(), "app")
    _save_pair(_render_mail_icon(), "skin_mail")
    _save_pair(_render_docs_icon(), "skin_docs")
    _save_pair(_render_writer_icon(), "skin_writer")
    _save_pair(_render_mono_dark_icon(), "skin_mono_dark")
    _save_pair(_render_mono_light_icon(), "skin_mono_light")


if __name__ == "__main__":
    main()
