from pathlib import Path
from io import BytesIO
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
import covers

BGM = "https://lain.bgm.tv/r/400/pic/cover/l/00/e1/296457_Y0CR0.jpg"
BOOK = "https://img9.doubanio.com/view/subject/l/public/s33660616.jpg"
GAME = "https://img3.doubanio.com/lpic/s35714928.jpg"


def fixture(size):
    data = BytesIO()
    Image.new("RGBA", size, (255, 0, 0, 0)).save(data, format="PNG")
    return data.getvalue()


class CoverTests(unittest.TestCase):
    def test_dimensions(self):
        for size, height in [((400, 563), 450), ((270, 405), 480), ((640, 360), 180)]:
            jpeg, h = covers.resize(fixture(size))
            self.assertEqual(h, height)
            with Image.open(BytesIO(jpeg)) as im:
                self.assertEqual(im.format, "JPEG")
                self.assertEqual(im.size, (320, height))
                self.assertEqual(im.getpixel((0, 0)), (255, 255, 255))

    def test_cache_and_markup(self):
        urls = [BOOK, BGM, GAME, BOOK, BOOK.replace("/l/", "/s/")]
        with tempfile.TemporaryDirectory() as root, patch("covers.download", return_value=fixture((540, 810))) as get:
            cache = covers.prepare(urls, Path(root), "https://example.com/feed/")
            self.assertEqual(get.call_count, 3)
            self.assertEqual(cache, covers.prepare(urls, Path(root), "https://example.com/feed"))
            self.assertEqual(get.call_count, 3)
            for url in urls:
                html = covers.cover_html(url, "https://example.com", 'A & "B"', cache)
                self.assertIn('src="https://example.com/feed/covers/320/', html)
                self.assertIn('width="320" height="480"', html)
                self.assertIn('max-width:100%;height:auto', html)
                self.assertIn('A &amp; &quot;B&quot;', html)
                self.assertNotIn('align="left"', html)

    @patch("builtins.print")
    def test_failure(self, log):
        with tempfile.TemporaryDirectory() as root, patch("covers.download", return_value=b"<html>") as get:
            self.assertFalse(covers.prepare([BOOK, "https://example.com/test.jpg"], Path(root), "https://example.com"))
            self.assertEqual(get.call_count, 3)
            self.assertFalse(list(Path(root).rglob("*.jpg")))
            self.assertIn(BOOK, covers.cover_html(BOOK, "link", "title"))
            self.assertFalse(covers.cover_html("https://img9.doubanio.com@evil.invalid/", "link", "title"))
