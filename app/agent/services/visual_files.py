"""Load local images, PDFs, and presentations as labeled vision-model blocks."""

from contextlib import closing
from io import BytesIO
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import warnings
import zipfile

from PIL import Image, ImageOps, UnidentifiedImageError
import pypdfium2 as pdfium

MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_IMAGES = 50
MAX_IMAGE_BYTES = 3_750_000
MAX_EDGE = 1568
MAX_PDF_RENDER_SCALE = 2.0  # PDF points are 72 DPI; 2x renders at 144 DPI.
MAX_EXPANDED_POWERPOINT_BYTES = 250 * 1024 * 1024
POWERPOINT_TIMEOUT_SECONDS = 120
LEGACY_POWERPOINT_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
MAC_LIBREOFFICE_PATH = Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")

IMAGE_FORMATS = {
    ".png": "PNG",
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".gif": "GIF",
    ".webp": "WEBP",
}
ANIMATED_FORMATS = {"GIF", "WEBP"}


def load_visuals(file_path: str) -> list[tuple[str, dict]]:
    """Return (label, image block) pairs in page/frame order for a local file."""
    path = Path(file_path)
    if not path.is_file():
        raise ValueError("Input file does not exist or is not a regular file")
    if not 0 < path.stat().st_size <= MAX_FILE_BYTES:
        raise ValueError("Input file must be between 1 byte and 50 MiB")

    extension = path.suffix.lower()
    if extension == ".pdf":
        return render_pdf(path)
    if extension in {".ppt", ".pptx"}:
        return render_powerpoint(path)
    if extension in IMAGE_FORMATS:
        return _load_image_frames(path, IMAGE_FORMATS[extension])
    raise ValueError(f"Unsupported file type: {extension}")


def _load_image_frames(path: Path, expected_format: str) -> list[tuple[str, dict]]:
    """Validate the encoded format, then decode every supported frame."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(path) as source:
                if source.format != expected_format:
                    raise ValueError("File contents do not match the extension")

                frame_count = getattr(source, "n_frames", 1)
                if frame_count > MAX_IMAGES:
                    raise ValueError(f"At most {MAX_IMAGES} frames are supported")
                if frame_count != 1 and expected_format not in ANIMATED_FORMATS:
                    raise ValueError("Animated images are not supported for this format")

                output_format = "jpeg" if expected_format == "JPEG" else "png"
                frames = []
                for frame_index in range(frame_count):
                    source.seek(frame_index)
                    source.load()
                    label = f"Frame {frame_index + 1}" if frame_count > 1 else "Image 1"
                    frames.append((label, image_block(source, output_format)))
                return frames
    except (
        UnidentifiedImageError,
        OSError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        raise ValueError("Invalid, corrupt, or excessively large image") from exc


def image_block(image: Image.Image, output_format: str = "png") -> dict:
    """Orient, flatten transparency onto white, and encode within model limits."""
    image = ImageOps.exif_transpose(image).convert("RGBA")
    background = Image.new("RGBA", image.size, "white")
    image = Image.alpha_composite(background, image).convert("RGB")
    image.thumbnail((MAX_EDGE, MAX_EDGE))

    while True:
        output = BytesIO()
        image.save(output, format=output_format.upper())
        encoded_image = output.getvalue()
        if len(encoded_image) <= MAX_IMAGE_BYTES:
            return {
                "image": {
                    "format": output_format,
                    "source": {"bytes": encoded_image},
                }
            }

        # Dimension limits alone do not guarantee the encoded byte limit.
        smaller_size = (max(1, image.width // 2), max(1, image.height // 2))
        image.thumbnail(smaller_size)


def render_pdf(path: Path, label_prefix: str = "Page") -> list[tuple[str, dict]]:
    """Render complete pages, including scanned text, diagrams, and formulas."""
    try:
        with pdfium.PdfDocument(path) as document:
            page_count = len(document)
            if not 0 < page_count <= MAX_IMAGES:
                raise ValueError(f"PDF must contain between 1 and {MAX_IMAGES} pages")

            pages = []
            for page_index in range(page_count):
                with closing(document[page_index]) as page:
                    block = _render_pdf_page(page)
                pages.append((f"{label_prefix} {page_index + 1}", block))
            return pages
    except pdfium.PdfiumError as exc:
        raise ValueError("Cannot render PDF: it may be corrupt or password-protected") from exc


def _render_pdf_page(page: pdfium.PdfPage) -> dict:
    width, height = page.get_size()
    if not all(math.isfinite(dimension) and dimension > 0 for dimension in (width, height)):
        raise ValueError("PDF contains invalid page dimensions")

    render_scale = min(MAX_PDF_RENDER_SCALE, MAX_EDGE / max(width, height))
    with closing(page.render(scale=render_scale)) as bitmap:
        # Encode before closing the bitmap: the PIL image shares its memory.
        return image_block(bitmap.to_pil())


def render_powerpoint(path: Path) -> list[tuple[str, dict]]:
    """Validate a presentation, convert to PDF, and render its slide layouts."""
    _validate_powerpoint(path)
    executable = _find_libreoffice()

    with tempfile.TemporaryDirectory(prefix="studycore-slides-") as directory:
        pdf_path = _convert_powerpoint_to_pdf(path, executable, Path(directory))
        return render_pdf(pdf_path, label_prefix="Slide")


def _validate_powerpoint(path: Path) -> None:
    if path.suffix.lower() == ".pptx":
        try:
            with zipfile.ZipFile(path) as archive:
                required_entries = {"[Content_Types].xml", "ppt/presentation.xml"}
                if not required_entries.issubset(archive.namelist()):
                    raise ValueError("File is not a PowerPoint presentation")

                expanded_size = sum(entry.file_size for entry in archive.infolist())
                if expanded_size > MAX_EXPANDED_POWERPOINT_BYTES:
                    raise ValueError("Expanded PowerPoint content exceeds 250 MiB")
        except zipfile.BadZipFile as exc:
            raise ValueError("Invalid PPTX archive") from exc
        return

    with path.open("rb") as stream:
        signature = stream.read(len(LEGACY_POWERPOINT_SIGNATURE))
    if signature != LEGACY_POWERPOINT_SIGNATURE:
        raise ValueError("Invalid legacy PPT file")


def _find_libreoffice() -> str:
    executable = (
        os.environ.get("LIBREOFFICE_PATH")
        or shutil.which("soffice")
        or shutil.which("libreoffice")
    )
    if executable:
        return executable
    if MAC_LIBREOFFICE_PATH.is_file():
        return str(MAC_LIBREOFFICE_PATH)
    raise ValueError(
        "PowerPoint rendering requires LibreOffice; install it on the runtime "
        "host or set LIBREOFFICE_PATH to its soffice executable"
    )


def _convert_powerpoint_to_pdf(path: Path, executable: str, output_directory: Path) -> Path:
    # A private profile avoids interference with other conversions/open GUI sessions.
    profile_uri = (output_directory / "profile").as_uri()
    command = [
        executable,
        f"-env:UserInstallation={profile_uri}",
        "--headless",
        "--convert-to",
        "pdf:impress_pdf_Export",
        "--outdir",
        str(output_directory),
        str(path.resolve()),
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            timeout=POWERPOINT_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError(
            f"PowerPoint conversion timed out after {POWERPOINT_TIMEOUT_SECONDS} seconds"
        ) from exc
    except OSError as exc:
        raise ValueError("Could not start LibreOffice; check LIBREOFFICE_PATH") from exc

    pdf_path = output_directory / f"{path.stem}.pdf"
    if result.returncode != 0 or not pdf_path.is_file():
        raise ValueError("LibreOffice could not convert this PowerPoint presentation")
    if not 0 < pdf_path.stat().st_size <= MAX_FILE_BYTES:
        raise ValueError("Converted PowerPoint PDF must be between 1 byte and 50 MiB")
    return pdf_path
