from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageChops

from procedural_art import create_procedural_manga_frame


class ProceduralArtTests(unittest.TestCase):
    def test_fallback_is_visibly_detailed_and_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            first = Path(temp_dir) / "first.png"
            second = Path(temp_dir) / "second.png"
            create_procedural_manga_frame(first, 1)
            create_procedural_manga_frame(second, 1)

            with Image.open(first) as image:
                self.assertEqual(image.size, (1024, 1024))
                self.assertGreater(len(image.getcolors(maxcolors=1_100_000) or []), 300)
                raw = image.tobytes()
                red_pixels = sum(
                    1
                    for r, g, b in zip(raw[0::3], raw[1::3], raw[2::3])
                    if r > 150 and r > g * 1.7
                )
                self.assertGreater(red_pixels, 1000)
            with Image.open(first) as image_a, Image.open(second) as image_b:
                self.assertIsNone(ImageChops.difference(image_a, image_b).getbbox())


if __name__ == "__main__":
    unittest.main()
