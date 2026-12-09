import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from PIL import Image

from services.visual_files import load_visuals


class VisualFileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def make_image(self, name, format="PNG", size=(30, 20)):
        path = self.root / name
        Image.new("RGB", size, "red").save(path, format=format)
        return path

    def test_png_content_and_dimensions(self):
        path = self.make_image("slide.PNG", size=(4000, 1000))
        [(label, block)] = load_visuals(str(path))
        self.assertEqual(label, "Image 1")
        self.assertEqual(block["image"]["format"], "png")
        with Image.open(BytesIO(block["image"]["source"]["bytes"])) as image:
            self.assertEqual(image.size, (1568, 392))

    def test_mismatched_extension(self):
        path = self.make_image("fake.png", format="JPEG")
        with self.assertRaisesRegex(ValueError, "contents"):
            load_visuals(str(path))

    def test_jpeg_aliases_and_orientation(self):
        for name in ("photo.jpg", "photo.JPEG"):
            path = self.root / name
            image = Image.new("RGB", (30, 20), "blue")
            exif = Image.Exif()
            exif[274] = 6
            image.save(path, format="JPEG", exif=exif)
            [(_, block)] = load_visuals(str(path))
            self.assertEqual(block["image"]["format"], "jpeg")
            with Image.open(BytesIO(block["image"]["source"]["bytes"])) as result:
                self.assertEqual(result.format, "JPEG")
                self.assertEqual(result.size, (20, 30))

    def test_corrupt_image(self):
        path = self.root / "broken.png"
        path.write_bytes(b"not an image")
        with self.assertRaisesRegex(ValueError, "Invalid"):
            load_visuals(str(path))

    def test_unsupported_type(self):
        path = self.make_image("image.bmp", format="BMP")
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            load_visuals(str(path))

    def test_missing_file(self):
        with self.assertRaisesRegex(ValueError, "does not exist"):
            load_visuals(str(self.root / "missing.png"))


if __name__ == "__main__":
    unittest.main()
