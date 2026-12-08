"""Generate clean forest-green shield/reset icon for Windows (.ico) and macOS (.icns/.png)."""
from pathlib import Path
from PIL import Image, ImageDraw

OUT_DIR = Path(__file__).resolve().parent


def make_icon_image(size: int = 512) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad = int(size * 0.06)
    radius = int(size * 0.22)
    # Forest green rounded square background
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=radius,
        fill=(22, 101, 52, 255),
    )
    # Subtle inner cream ring
    ring_pad = int(size * 0.14)
    draw.rounded_rectangle(
        [ring_pad, ring_pad, size - ring_pad, size - ring_pad],
        radius=int(size * 0.16),
        outline=(236, 253, 245, 90),
        width=max(4, size // 48),
    )
    # Crisp white checkmark
    pts = [
        (size * 0.28, size * 0.52),
        (size * 0.44, size * 0.68),
        (size * 0.73, size * 0.35),
    ]
    draw.line(pts, fill=(250, 248, 244, 255), width=max(14, int(size * 0.095)), joint="curve")
    # Rounded endcaps
    r = int(size * 0.047)
    for x, y in pts:
        draw.ellipse([x - r, y - r, x + r, y + r], fill=(250, 248, 244, 255))
    return img


def main() -> None:
    img = make_icon_image(512)
    img.save(OUT_DIR / "codex_clean.png")
    img.save(
        OUT_DIR / "codex_clean.ico",
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )
    try:
        img.save(OUT_DIR / "codex_clean.icns", format="ICNS")
    except Exception:
        pass
    print("ICONS_GENERATED_OK")


if __name__ == "__main__":
    main()
