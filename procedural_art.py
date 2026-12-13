"""Deterministic CPU-generated fallback artwork for headless renders."""

from __future__ import annotations

import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter


def create_procedural_manga_frame(out_path: Path, index: int) -> None:
    """Create an original high-contrast manga-inspired scene without external assets."""
    rng = random.Random(index)
    size = 1024
    image = Image.new("RGB", (size, size))
    pixels = image.load()
    for y in range(size):
        blend = y / (size - 1)
        color = (
            int(18 - 10 * blend),
            int(20 - 14 * blend),
            int(31 - 17 * blend),
        )
        for x in range(size):
            pixels[x, y] = color

    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    moon_x = 650 if index % 2 else 390
    glow_draw.ellipse((moon_x - 185, 165, moon_x + 185, 535), fill=(178, 15, 34, 125))
    glow = glow.filter(ImageFilter.GaussianBlur(75))
    image = Image.alpha_composite(image.convert("RGBA"), glow).convert("RGB")
    draw = ImageDraw.Draw(image)

    draw.ellipse((moon_x - 112, 225, moon_x + 112, 449), fill=(115, 18, 35), outline=(238, 58, 64), width=5)
    for _ in range(140):
        x = rng.randint(55, 969)
        y = rng.randint(65, 900)
        radius = rng.choice((1, 2, 3))
        color = rng.choice(((205, 194, 187), (147, 42, 48), (93, 88, 98)))
        draw.ellipse((x, y, x + radius, y + radius), fill=color)

    horizon = 690 + (index % 3) * 28
    draw.polygon(
        [(0, horizon), (180, 475), (315, 632), (485, 445), (680, 660), (850, 495), (1024, 650), (1024, 1024), (0, 1024)],
        fill=(23, 24, 31),
    )
    draw.line([(0, horizon), (180, 475), (315, 632), (485, 445), (680, 660), (850, 495), (1024, 650)], fill=(110, 39, 48), width=6)
    for x in range(45, 1024, 115):
        height = rng.randint(45, 155)
        draw.polygon(
            [(x, horizon + 65), (x + 25, horizon - height), (x + 75, horizon + 30), (x + 105, horizon + 60)],
            fill=(12, 14, 21),
        )

    for _ in range(28):
        x = rng.randint(-120, 900)
        y = rng.randint(90, 720)
        draw.line((x, y, x + rng.randint(90, 260), y - rng.randint(10, 95)), fill=(101, 34, 43), width=rng.randint(2, 5))

    offset = (index % 4 - 1.5) * 24
    cx = int(512 + offset)
    armor = (19, 20, 26)
    edge = (177, 174, 178)
    red = (241, 42, 55)

    # A generic armored silhouette keeps the fallback original rather than depicting a known character.
    draw.polygon([(cx - 72, 462), (cx - 150, 500), (cx - 184, 635), (cx - 116, 665), (cx - 86, 574)], fill=armor, outline=edge)
    draw.polygon([(cx + 72, 462), (cx + 150, 500), (cx + 184, 635), (cx + 116, 665), (cx + 86, 574)], fill=armor, outline=edge)
    draw.polygon(
        [(cx - 70, 424), (cx + 70, 424), (cx + 103, 570), (cx + 66, 686), (cx - 66, 686), (cx - 103, 570)],
        fill=armor,
        outline=edge,
    )
    draw.ellipse((cx - 66, 278, cx + 66, 414), fill=(16, 17, 22), outline=edge, width=5)
    draw.polygon(
        [(cx - 57, 310), (cx - 125, 250), (cx - 73, 339), (cx - 145, 315), (cx - 74, 370), (cx + 58, 308), (cx + 133, 255), (cx + 81, 349), (cx + 145, 330), (cx + 68, 382)],
        fill=(13, 14, 19),
        outline=edge,
    )
    draw.line((cx - 39, 365, cx - 10, 358), fill=red, width=8)
    draw.line((cx + 10, 358, cx + 39, 365), fill=red, width=8)
    draw.line((cx - 48, 475, cx + 47, 475), fill=(91, 94, 103), width=5)
    draw.line((cx - 52, 528, cx + 52, 528), fill=(91, 94, 103), width=4)
    draw.polygon([(cx - 65, 684), (cx - 4, 684), (cx - 30, 872), (cx - 101, 892)], fill=armor, outline=edge)
    draw.polygon([(cx + 5, 684), (cx + 66, 684), (cx + 101, 892), (cx + 30, 872)], fill=armor, outline=edge)

    sword_x = cx + 206 if index % 2 else cx - 206
    sword_end = sword_x + (105 if index % 2 else -105)
    draw.line((sword_x, 520, sword_end, 210), fill=(206, 210, 218), width=13)
    draw.line((sword_x - 24, 535, sword_x + 25, 551), fill=red, width=12)
    draw.line((sword_x, 520, sword_end, 210), fill=(247, 66, 75), width=3)

    for _ in range(60):
        x = rng.randint(70, 954)
        y = rng.randint(130, 945)
        if rng.random() < 0.55:
            draw.line((x, y, x + rng.randint(-25, 25), y - rng.randint(18, 70)), fill=(211, 51, 61), width=2)

    draw.rectangle((30, 30, 994, 994), outline=(207, 42, 55), width=5)
    draw.line((56, 76, 238, 76), fill=(231, 53, 64), width=8)
    draw.line((786, 948, 968, 948), fill=(231, 53, 64), width=8)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(out_path, format="PNG")
