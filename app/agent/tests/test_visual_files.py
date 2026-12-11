import subprocess
import tempfile
import unittest
import zipfile
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from studycore_runtime.services.visual_files import load_visuals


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
        with patch("studycore_runtime.services.visual_files.MAX_IMAGES", 1):
            with self.assertRaisesRegex(ValueError, "pages"):
                load_visuals(str(self.make_pdf()))

    def test_corrupt_pdf(self):
        path = self.root / "corrupt.pdf"
        path.write_bytes(b"invalid pdf")
        with self.assertRaisesRegex(ValueError, "Cannot render PDF"):
            load_visuals(str(path))

    def make_presentation(self, suffix=".pptx"):
        path = self.root / f"lecture slides{suffix}"
        if suffix == ".pptx":
            # Container validation fixture; conversion is mocked in unit tests.
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("[Content_Types].xml", "<Types/>")
                archive.writestr("ppt/presentation.xml", "<presentation/>")
        else:
            path.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1fixture")
        return path

    def test_powerpoint_conversion_and_cleanup(self):
        pdf_bytes = self.make_pdf().read_bytes()
        output_directories = []

        def convert(command, **kwargs):
            self.assertEqual(kwargs["timeout"], 120)
            self.assertNotIn("shell", kwargs)
            destination = Path(command[command.index("--outdir") + 1])
            output_directories.append(destination)
            source = Path(command[-1])
            self.assertTrue(source.is_absolute())
            (destination / f"{source.stem}.pdf").write_bytes(pdf_bytes)
            return SimpleNamespace(returncode=0)

        with patch.dict("os.environ", {"LIBREOFFICE_PATH": "/test/soffice"}):
            with patch("studycore_runtime.services.visual_files.subprocess.run", side_effect=convert):
                for suffix in (".ppt", ".pptx"):
                    visuals = load_visuals(str(self.make_presentation(suffix)))
                    self.assertEqual([label for label, _ in visuals], ["Slide 1", "Slide 2"])
        self.assertTrue(all(not path.exists() for path in output_directories))

    def test_powerpoint_missing_converter(self):
        path = self.make_presentation()
        with patch.dict("os.environ", {"LIBREOFFICE_PATH": "/missing/soffice"}):
            with self.assertRaisesRegex(ValueError, "Could not start LibreOffice"):
                load_visuals(str(path))

    def test_powerpoint_timeout_and_failed_conversion(self):
        path = self.make_presentation()
        with patch.dict("os.environ", {"LIBREOFFICE_PATH": "/test/soffice"}):
            with patch("studycore_runtime.services.visual_files.subprocess.run",
                       side_effect=subprocess.TimeoutExpired("soffice", 120)):
                with self.assertRaisesRegex(ValueError, "timed out"):
                    load_visuals(str(path))
            for code in (0, 1):
                with patch("studycore_runtime.services.visual_files.subprocess.run",
                           return_value=SimpleNamespace(returncode=code)):
                    with self.assertRaisesRegex(ValueError, "could not convert"):
                        load_visuals(str(path))

    def test_fake_powerpoint_rejected(self):
        for suffix in (".ppt", ".pptx"):
            path = self.root / f"fake{suffix}"
            path.write_bytes(b"not a presentation")
            with self.assertRaisesRegex(ValueError, "Invalid"):
                load_visuals(str(path))

    def test_frame_limit_rejects_instead_of_truncating(self):
        path = self.make_animation("animated.gif", "GIF")
        with patch("studycore_runtime.services.visual_files.MAX_IMAGES", 1):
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
