"""Style Copier, lessons from VidReaper's Video Reaper (10-21): our test scenes go over CLEAN reference footage.

- measure.text_lines: one frame's text-line cells (text_zones' heuristic, now shared) — text found on a frame with
  caption lines, none on plain picture; text_zones reads the same as before;
- build.clean_ground: the frame under the kit's test scenes has no text of its own, is not dark or flat, and is the one
  nearest the middle on a tie; test_media falls back to the middle frame when nothing qualifies.

Run:
    cd Frontier && /usr/bin/python3 -m unittest tests.test_stylecopy_reaper -v

No Claude, no network, no Chromium.
"""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
os.environ.setdefault("FRONTIER_STYLECOPY_DIR", tempfile.mkdtemp(prefix="stylecopy-reaper-test-"))

from stylecopy import build as B  # noqa: E402
from stylecopy import measure as M  # noqa: E402


def _picture(path: Path, text: bool = False, dark: bool = False, flat: bool = False, seed: int = 1) -> Path:
    """A 640x360 'footage' frame: smooth colour noise (detail without lines), optionally two white caption lines."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    rng = np.random.default_rng(seed)
    if flat:
        im = Image.new("RGB", (640, 360), (90, 90, 90))
    else:
        a = rng.integers(0, 255, (45, 80, 3), dtype=np.uint8)
        im = Image.fromarray(a).resize((640, 360), Image.BICUBIC).filter(ImageFilter.GaussianBlur(3))
        if dark:
            im = im.point(lambda v: v // 12)
    if text:
        d = ImageDraw.Draw(im)
        for y in (270, 305):
            d.rectangle((120, y, 520, y + 22), fill=(10, 10, 10))
            for x in range(130, 510, 14):
                d.rectangle((x, y + 5, x + 8, y + 17), fill=(255, 255, 255))
    im.save(path, "JPEG", quality=92)
    return path


class TextLines(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_lines(self):
        with_text = M.text_lines(_picture(self.d / "t.jpg", text=True))
        clean = M.text_lines(_picture(self.d / "c.jpg"))
        self.assertGreater(int(with_text.sum()), 0)
        self.assertEqual(int(clean.sum()), 0)
        self.assertIsNone(M.text_lines(self.d / "missing.jpg"))

    def test_zones_unchanged(self):
        paths = [_picture(self.d / f"z{i}.jpg", text=(i % 2 == 0), seed=i) for i in range(4)]
        tz = M.text_zones(paths, (1920, 1080))
        self.assertEqual(tz["frames"], 4)
        self.assertEqual(tz["frames_with_text"], 0.5)
        self.assertEqual(len(tz["grid"]), 18)


class CleanGround(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_pick(self):
        fr = [_picture(self.d / "0.jpg", text=True, seed=1), _picture(self.d / "1.jpg", dark=True, seed=2),
              _picture(self.d / "2.jpg", text=True, seed=3), _picture(self.d / "3.jpg", seed=4),
              _picture(self.d / "4.jpg", flat=True), _picture(self.d / "5.jpg", text=True, seed=5)]
        self.assertEqual(B.clean_ground([str(f) for f in fr]), str(fr[3]))    # the one clean, readable frame
        both = [_picture(self.d / "a.jpg", seed=6), _picture(self.d / "b.jpg", seed=7), _picture(self.d / "c.jpg", seed=8)]
        self.assertEqual(B.clean_ground([str(f) for f in both]), str(both[1]))   # a tie: the middle one
        self.assertIsNone(B.clean_ground([str(_picture(self.d / "k.jpg", dark=True))]))

    def test_tinted_plate_is_not_footage(self):
        from PIL import Image
        red = self.d / "red.jpg"
        im = Image.open(_picture(self.d / "base.jpg", seed=3)).convert("RGB")
        Image.blend(im, Image.new("RGB", im.size, (230, 20, 20)), 0.75).save(red, "JPEG", quality=92)
        self.assertTrue(B._one_hue(red))
        self.assertFalse(B._one_hue(_picture(self.d / "plain.jpg", seed=4)))
        self.assertEqual(B.clean_ground([str(red), str(self.d / "plain.jpg")]), str(self.d / "plain.jpg"))

    def test_test_media_uses_it(self):
        jd = self.d / "job"
        f2 = jd / "frames" / "f2"
        f2.mkdir(parents=True)
        for i in range(8):
            _picture(f2 / f"f_{i:04d}.jpg", text=(i != 6), seed=10 + i)
        media = B.test_media(jd)
        self.assertEqual(Path(media["ground"]).name, "f_0006.jpg")


if __name__ == "__main__":
    unittest.main()
