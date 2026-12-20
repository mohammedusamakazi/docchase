"""Build docs/images/demo.gif from the screenshots the e2e walkthrough saves.

Download the `e2e-demo` artifact of a green e2e run, then:

    python scripts/demo_gif.py <artifact>/web/screenshots docs/images/demo.gif [font file]

The default font is Avenir Next (macOS); pass any TrueType font elsewhere.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

NAVY, TEAL, OFF_WHITE = (18, 26, 43), (14, 124, 107), (246, 245, 241)
WIDTH, HEIGHT, BAND = 960, 600, 64
SECONDS_PER_FRAME = 3.2
FRAMES = (
    ("1-phone", "A client replies on WhatsApp: a bill, a promise, a part payment"),
    ("3-case", "A manipulation attempt is caught in code and sent to a person"),
    ("2-review", "Money waits for the owner; uncertain fields are flagged for review"),
    ("4-autonomy", "Autonomy per action, earned in shadow mode; one click stops it all"),
    ("5-savings", "Hours saved, documents read, and $0 cloud cost with local models"),
    ("6-audit", "Every step in a hash-chained audit log, verified on demand"),
)


def _font(path: str, size: int, bold: bool) -> ImageFont.FreeTypeFont:
    if path.endswith(".ttc"):  # Avenir Next: 0 is Bold, 2 is Demi Bold
        return ImageFont.truetype(path, size, index=0 if bold else 2)
    return ImageFont.truetype(path, size)


def build(source: Path, output: Path, font_path: str) -> None:
    caption_font = _font(font_path, 24, bold=False)
    step_font = _font(font_path, 20, bold=True)
    frames = []
    for number, (name, caption) in enumerate(FRAMES, start=1):
        shot = Image.open(source / f"{name}.png").convert("RGB")
        shot = shot.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
        frame = Image.new("RGB", (WIDTH, HEIGHT + BAND), NAVY)
        frame.paste(shot, (0, BAND))
        draw = ImageDraw.Draw(frame)
        draw.rectangle([0, BAND - 4, WIDTH, BAND], fill=TEAL)
        step = f"{number}/{len(FRAMES)}"
        draw.text((24, 19), step, font=step_font, fill=TEAL)
        draw.text(
            (40 + draw.textlength(step, font=step_font), 16),
            caption,
            font=caption_font,
            fill=OFF_WHITE,
        )
        frames.append(
            frame.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        )
    frames[0].save(
        output,
        save_all=True,
        append_images=frames[1:],
        duration=int(SECONDS_PER_FRAME * 1000),
        loop=0,
        optimize=True,
    )


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    build(
        Path(sys.argv[1]),
        Path(sys.argv[2]),
        sys.argv[3] if len(sys.argv) > 3 else "/System/Library/Fonts/Avenir Next.ttc",
    )
