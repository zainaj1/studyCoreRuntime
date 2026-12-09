import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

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

    def make_animation(self, name, format):
        path = self.root / name
        frames = [Image.new("RGB", (20, 10), color) for color in ("red", "blue")]
        frames[0].save(path, format=format, save_all=True, append_images=frames[1:],
                       duration=100, loop=0, lossless=True)
        return path

    def assert_animation(self, path):
        visuals = load_visuals(str(path))
        self.assertEqual([label for label, _ in visuals], ["Frame 1", "Frame 2"])
        pixels = []
        for _, block in visuals:
            self.assertEqual(block["image"]["format"], "png")
            with Image.open(BytesIO(block["image"]["source"]["bytes"])) as image:
                pixels.append(image.getpixel((0, 0)))
        self.assertEqual(pixels, [(255, 0, 0), (0, 0, 255)])

    def test_gif_frames_in_order(self):
        self.assert_animation(self.make_animation("animated.gif", "GIF"))

    def test_webp_frames_in_order(self):
        self.assert_animation(self.make_animation("animated.webp", "WEBP"))

    def test_static_webp(self):
        path = self.make_image("slide.WEBP", "WEBP")
        [(label, block)] = load_visuals(str(path))
        self.assertEqual(label, "Image 1")
        with Image.open(BytesIO(block["image"]["source"]["bytes"])) as image:
            self.assertEqual(image.size, (30, 20))
            self.assertEqual(image.format, "PNG")

    def make_pdf(self):
        path = self.root / "slides.pdf"
        pages = [Image.new("RGB", (200, 100), color) for color in ("red", "blue")]
        pages[0].save(path, format="PDF", save_all=True, append_images=pages[1:])
        return path

    def test_pdf_renders_all_pages_in_order(self):
        visuals = load_visuals(str(self.make_pdf()))
        self.assertEqual([label for label, _ in visuals], ["Page 1", "Page 2"])
        for index, (_, block) in enumerate(visuals):
            with Image.open(BytesIO(block["image"]["source"]["bytes"])) as image:
                self.assertEqual(image.size, (400, 200))
                pixel = image.getpixel((100, 50))
                self.assertGreater(pixel[0 if index == 0 else 2], 240)

    def test_pdf_page_limit(self):
        with patch("services.visual_files.MAX_IMAGES", 1):
            with self.assertRaisesRegex(ValueError, "pages"):
                load_visuals(str(self.make_pdf()))

    def test_corrupt_pdf(self):
        path = self.root / "corrupt.pdf"
        path.write_bytes(b"invalid pdf")
        with self.assertRaisesRegex(ValueError, "Cannot render PDF"):
            load_visuals(str(path))

    def test_frame_limit_rejects_instead_of_truncating(self):
        path = self.make_animation("animated.gif", "GIF")
        with patch("services.visual_files.MAX_IMAGES", 1):
            with self.assertRaisesRegex(ValueError, "frames"):
                load_visuals(str(path))

    def test_transparent_gif_has_white_background(self):
        path = self.root / "transparent.gif"
        Image.new("RGBA", (10, 10), (0, 0, 0, 0)).save(path, format="GIF")
        [(_, block)] = load_visuals(str(path))
        with Image.open(BytesIO(block["image"]["source"]["bytes"])) as image:
            self.assertEqual(image.getpixel((0, 0)), (255, 255, 255))

    def test_unsupported_type(self):
        path = self.make_image("image.bmp", format="BMP")
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            load_visuals(str(path))

    def test_missing_file(self):
        with self.assertRaisesRegex(ValueError, "does not exist"):
            load_visuals(str(self.root / "missing.png"))


if __name__ == "__main__":
    unittest.main()
