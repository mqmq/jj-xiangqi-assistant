#!/usr/bin/env python3
"""生成应用 Logo 与 macOS/Windows 图标。

需要开发依赖 pillow: pip install pillow
输出:
  assets/logo.png       1024x1024 主图
  assets/logo_64.png    标题栏用
  assets/icon.icns      macOS 图标
  assets/icon.ico       Windows 图标
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
SIZE = 1024

INK_TOP = (15, 23, 42)
INK_BOTTOM = (30, 41, 59)
GOLD = (245, 196, 99)
GOLD_DARK = (196, 144, 54)
CREAM = (255, 247, 230)
RED = (190, 36, 36)
RED_DARK = (126, 20, 20)
WOOD = (124, 90, 58)

CJK_FONTS = [
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
]


def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in CJK_FONTS:
        if Path(candidate).is_file():
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                continue
    return ImageFont.load_default()


def rounded_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    return mask


def render_logo(size: int = SIZE) -> Image.Image:
    scale = size / SIZE
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # 渐变底色
    for y in range(size):
        ratio = y / max(1, size - 1)
        color = tuple(
            int(INK_TOP[i] + (INK_BOTTOM[i] - INK_TOP[i]) * ratio) for i in range(3)
        ) + (255,)
        draw.line([(0, y), (size, y)], fill=color)

    # 棋盘暗纹
    grid = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(grid)
    margin = int(150 * scale)
    step = (size - 2 * margin) // 8
    for index in range(9):
        offset = margin + index * step
        grid_fill = (245, 196, 99, 26)
        grid_width = max(2, int(4 * scale))
        low, high = int(120 * scale), size - int(120 * scale)
        gdraw.line([(offset, low), (offset, high)], fill=grid_fill, width=grid_width)
        gdraw.line([(low, offset), (high, offset)], fill=grid_fill, width=grid_width)
    img.alpha_composite(grid)

    # 外框
    outer = int(54 * scale)
    draw.rounded_rectangle(
        (outer, outer, size - outer, size - outer),
        radius=int(190 * scale),
        outline=GOLD,
        width=max(4, int(18 * scale)),
    )
    inner = int(86 * scale)
    draw.rounded_rectangle(
        (inner, inner, size - inner, size - inner),
        radius=int(160 * scale),
        outline=GOLD_DARK,
        width=max(2, int(6 * scale)),
    )

    # 棋子阴影
    cx, cy = size // 2, size // 2
    radius = int(318 * scale)
    shadow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow)
    sdraw.ellipse(
        (cx - radius, cy - radius + int(26 * scale), cx + radius, cy + radius + int(26 * scale)),
        fill=(0, 0, 0, 110),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(int(24 * scale)))
    img.alpha_composite(shadow)
    draw = ImageDraw.Draw(img)

    # 棋子本体
    draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=RED)
    inner_radius = radius - int(26 * scale)
    draw.ellipse(
        (cx - inner_radius, cy - inner_radius, cx + inner_radius, cy + inner_radius),
        outline=CREAM,
        width=max(3, int(16 * scale)),
    )
    draw.ellipse(
        (cx - inner_radius + int(26 * scale), cy - inner_radius + int(26 * scale),
         cx + inner_radius - int(26 * scale), cy + inner_radius - int(26 * scale)),
        outline=(CREAM[0], CREAM[1], CREAM[2], 120),
        width=max(1, int(5 * scale)),
    )

    # 中央“帅”字
    font = load_font(int(400 * scale))
    draw.text((cx, cy + int(8 * scale)), "帅", font=font, fill=CREAM, anchor="mm")

    return img


def export_icns(logo: Image.Image) -> None:
    iconset = ASSETS / "icon.iconset"
    if iconset.exists():
        shutil.rmtree(iconset)
    iconset.mkdir()
    specs = [
        ("icon_16x16.png", 16),
        ("icon_16x16@2x.png", 32),
        ("icon_32x32.png", 32),
        ("icon_32x32@2x.png", 64),
        ("icon_128x128.png", 128),
        ("icon_128x128@2x.png", 256),
        ("icon_256x256.png", 256),
        ("icon_256x256@2x.png", 512),
        ("icon_512x512.png", 512),
        ("icon_512x512@2x.png", 1024),
    ]
    for name, size in specs:
        logo.resize((size, size), Image.LANCZOS).save(iconset / name)
    if sys.platform == "darwin":
        subprocess.run(
            ["/usr/bin/iconutil", "-c", "icns", str(iconset), "-o", str(ASSETS / "icon.icns")],
            check=True,
        )
        shutil.rmtree(iconset)
    else:
        shutil.rmtree(iconset)


def main() -> int:
    ASSETS.mkdir(exist_ok=True)
    logo = render_logo(SIZE)
    logo.save(ASSETS / "logo.png")
    logo.resize((64, 64), Image.LANCZOS).save(ASSETS / "logo_64.png")
    logo.resize((256, 256), Image.LANCZOS).save(ASSETS / "logo_256.png")
    logo.save(
        ASSETS / "icon.ico",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    export_icns(logo)
    print("已生成 assets/logo.png, logo_64.png, logo_256.png, icon.ico, icon.icns")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
