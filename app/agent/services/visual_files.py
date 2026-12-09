"""Turn local educational files into bounded image blocks for a vision model."""

from io import BytesIO
from pathlib import Path
import warnings
import math
import os
import shutil
import subprocess
import tempfile
import zipfile

from PIL import Image, ImageOps, UnidentifiedImageError
import pypdfium2 as pdfium

MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_IMAGES = 50
MAX_IMAGE_BYTES = 3_750_000
MAX_EDGE = 1568
IMAGE_FORMATS = {
    ".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG",
    ".gif": "GIF", ".webp": "WEBP",
}
ANIMATED_FORMATS = {"GIF", "WEBP"}


def render_powerpoint(path: Path) -> list[tuple[str, dict]]:
    """Convert a presentation with LibreOffice, then render its slide layouts."""
    if path.suffix.lower() == ".pptx":
        try:
            with zipfile.ZipFile(path) as archive:
                if not {"[Content_Types].xml", "ppt/presentation.xml"} <= set(archive.namelist()):
                    raise ValueError("File is not a PowerPoint presentation")
                if sum(item.file_size for item in archive.infolist()) > 250 * 1024 * 1024:
                    raise ValueError("Expanded PowerPoint content exceeds 250 MiB")
        except zipfile.BadZipFile as exc:
            raise ValueError("Invalid PPTX archive") from exc
    else:
        with path.open("rb") as stream:
            if stream.read(8) != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
                raise ValueError("Invalid legacy PPT file")

    executable = os.environ.get("LIBREOFFICE_PATH") or shutil.which("soffice") or shutil.which("libreoffice")
    mac_executable = Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")
    if executable is None and mac_executable.is_file():
        executable = str(mac_executable)
    if not executable:
        raise ValueError("PowerPoint rendering requires LibreOffice; install it on the runtime "
                         "host or set LIBREOFFICE_PATH to its soffice executable")
    with tempfile.TemporaryDirectory(prefix="studycore-slides-") as directory:
        root = Path(directory)
        # A private profile avoids interference with other conversions/open GUI sessions.
        command = [executable, f"-env:UserInstallation={(root / 'profile').as_uri()}",
                   "--headless", "--convert-to", "pdf:impress_pdf_Export",
                   "--outdir", str(root), str(path.resolve())]
        try:
            result = subprocess.run(command, capture_output=True, timeout=120, check=False)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("PowerPoint conversion timed out after 120 seconds") from exc
        except OSError as exc:
            raise ValueError("Could not start LibreOffice; check LIBREOFFICE_PATH") from exc
        pdf = root / f"{path.stem}.pdf"
        if result.returncode != 0 or not pdf.is_file():
            raise ValueError("LibreOffice could not convert this PowerPoint presentation")
        if not 0 < pdf.stat().st_size <= MAX_FILE_BYTES:
            raise ValueError("Converted PowerPoint PDF must be between 1 byte and 50 MiB")
        return render_pdf(pdf, label_prefix="Slide")


def render_pdf(path: Path, label_prefix: str = "Page") -> list[tuple[str, dict]]:
    """Render complete pages, including scanned text, diagrams, and formulas."""
    try:
        with pdfium.PdfDocument(path) as document:
            count = len(document)
            if not 0 < count <= MAX_IMAGES:
                raise ValueError(f"PDF must contain between 1 and {MAX_IMAGES} pages")
            results = []
            for index in range(count):
                page = document[index]
                try:
                    width, height = page.get_size()
                    if not all(math.isfinite(n) and n > 0 for n in (width, height)):
                        raise ValueError("PDF contains invalid page dimensions")
                    bitmap = page.render(scale=min(2.0, MAX_EDGE / max(width, height)))
                    try:
                        results.append((f"{label_prefix} {index + 1}",
                                        image_block(bitmap.to_pil())))
                    finally:
                        bitmap.close()
                finally:
                    page.close()
            return results
    except pdfium.PdfiumError as exc:
        raise ValueError("Cannot render PDF: it may be corrupt or password-protected") from exc


def image_block(image: Image.Image, output_format: str = "png") -> dict:
    """Apply orientation, bound dimensions, and encode actual image bytes."""
    image = ImageOps.exif_transpose(image).convert("RGBA")
    background = Image.new("RGBA", image.size, "white")
    image = Image.alpha_composite(background, image).convert("RGB")
    image.thumbnail((MAX_EDGE, MAX_EDGE))
    while True:
        output = BytesIO()
        image.save(output, format=output_format.upper())
        data = output.getvalue()
        if len(data) <= MAX_IMAGE_BYTES:
            return {"image": {"format": output_format, "source": {"bytes": data}}}
        image.thumbnail((max(1, image.width // 2), max(1, image.height // 2)))


def load_visuals(file_path: str) -> list[tuple[str, dict]]:
    """Load a validated local file; labels preserve page/frame order."""
    path = Path(file_path)
    if not path.is_file():
        raise ValueError("Input file does not exist or is not a regular file")
    if not 0 < path.stat().st_size <= MAX_FILE_BYTES:
        raise ValueError("Input file must be between 1 byte and 50 MiB")
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return render_pdf(path)
    if suffix in {".ppt", ".pptx"}:
        return render_powerpoint(path)
    expected = IMAGE_FORMATS.get(suffix)
    if expected is None:
        raise ValueError(f"Unsupported file type: {suffix}")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(path) as source:
                if source.format != expected:
                    raise ValueError("File contents do not match the extension")
                count = getattr(source, "n_frames", 1)
                if count > MAX_IMAGES:
                    raise ValueError(f"At most {MAX_IMAGES} frames are supported")
                if count != 1 and expected not in ANIMATED_FORMATS:
                    raise ValueError("Animated images are not supported for this format")
                output_format = "jpeg" if expected == "JPEG" else "png"
                results = []
                for index in range(count):
                    source.seek(index)
                    source.load()
                    label = f"Frame {index + 1}" if count > 1 else "Image 1"
                    results.append((label, image_block(source, output_format)))
                return results
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:
        raise ValueError("Invalid, corrupt, or excessively large image") from exc
