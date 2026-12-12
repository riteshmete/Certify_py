import re
import zipfile
from pathlib import Path
from typing import BinaryIO

from PIL import Image, ImageDraw, ImageFont

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "certificate_output"

# Arial Bold on Windows and macOS; Liberation Sans is its Linux equivalent.
FONT_FILES = ("arialbd.ttf", "Arial Bold.ttf", "LiberationSans-Bold.ttf")


class CertificateError(Exception):
    """The uploaded files cannot be turned into certificates."""


def read_names(csv: BinaryIO) -> list[str]:
    """Return the first column of every non-empty row after the header."""
    lines = csv.read().decode("utf-8", errors="replace").splitlines()
    names = (line.split(",")[0].strip() for line in lines[1:])
    return [name for name in names if name]


def load_template(file: BinaryIO) -> Image.Image:
    try:
        image = Image.open(file).convert("RGBA")
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as e:
        raise CertificateError("Invalid template image.") from e

    # Transparent areas become black, as in the Java version.
    background = Image.new("RGBA", image.size, "black")
    return Image.alpha_composite(background, image).convert("RGB")


def load_font(size: int) -> ImageFont.FreeTypeFont:
    for font_file in FONT_FILES:
        try:
            return ImageFont.truetype(font_file, size)
        except OSError:
            continue
    raise RuntimeError("Arial Bold font was not found on this computer.")


def create_certificate(
    template: Image.Image, name: str, x: int, y: int, font: ImageFont.FreeTypeFont
) -> Path:
    """Draw the name centred on (x, y) and save the certificate as a PNG."""
    certificate = template.copy()
    draw = ImageDraw.Draw(certificate)
    ascent, descent = font.getmetrics()
    position = (
        x - round(draw.textlength(name, font=font)) // 2,
        y + (ascent - descent) // 2,
    )
    draw.text(position, name, font=font, fill="black", anchor="ls")  # left baseline

    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "", re.sub(r"\s+", "_", name))
    path = OUTPUT_DIR / f"{safe_name}_Certificate.png"
    certificate.save(path)
    return path


def generate_certificates(
    template_file: BinaryIO, csv_file: BinaryIO, x: int, y: int, font_size: int
) -> Path:
    """Create one certificate per name and return the path of the ZIP."""
    template = load_template(template_file)
    names = read_names(csv_file)
    if not names:
        raise CertificateError("CSV contains no student names.")

    font = load_font(font_size)
    OUTPUT_DIR.mkdir(exist_ok=True)

    paths = []
    for name in names:
        try:
            paths.append(create_certificate(template, name, x, y, font))
        except Exception as e:
            print(f"Failed to generate certificate for {name}: {e}")
    if not paths:
        raise RuntimeError("No certificates were generated.")
    print(f"Generated {len(paths)} certificates.")

    zip_path = OUTPUT_DIR / "certificates.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in paths:
            archive.write(path, path.name)
    return zip_path
