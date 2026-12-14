import io
import re
import secrets
import zipfile
from typing import BinaryIO

import qrcode
from PIL import Image, ImageDraw, ImageFont

from app import database

# Arial Bold on Windows and macOS; Liberation Sans is its Linux equivalent.
FONT_FILES = ("arialbd.ttf", "Arial Bold.ttf", "LiberationSans-Bold.ttf")
# Regular Arial, for the certificate ID under the QR code.
ID_FONT_FILES = ("arial.ttf", "Arial.ttf", "LiberationSans-Regular.ttf")


class CertificateError(Exception):
    """The uploaded files cannot be turned into certificates."""


def read_names(csv_text: str) -> list[str]:
    """Return the first column of every non-empty row after the header."""
    lines = csv_text.splitlines()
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


def load_font(size: int, files=FONT_FILES) -> ImageFont.FreeTypeFont:
    for font_file in files:
        try:
            return ImageFont.truetype(font_file, size)
        except OSError:
            continue
    raise RuntimeError("Arial Bold font was not found on this computer.")


def add_qr_code(certificate: Image.Image, certificate_id: str, verify_url: str) -> None:
    """Put a QR code linking to the verify page in the bottom-right corner, with the ID under it."""
    width, height = certificate.size
    size = width // 8
    margin = width // 25
    id_font = load_font(max(size // 8, 8), ID_FONT_FILES)

    qr = qrcode.make(verify_url).get_image().convert("RGB").resize((size, size))
    left = width - margin - size
    top = height - margin - size - id_font.size * 2
    certificate.paste(qr, (left, top))

    draw = ImageDraw.Draw(certificate)
    draw.text((left + size // 2, top + size + id_font.size // 2), f"ID: {certificate_id}",
              font=id_font, fill="black", anchor="mt")  # centred under the QR code


def create_certificate(
    template: Image.Image, name: str, x: int, y: int, font: ImageFont.FreeTypeFont,
    certificate_id: str, verify_url: str,
) -> bytes:
    """Draw the name centred on (x, y) and return the certificate as PNG bytes."""
    certificate = template.copy()
    draw = ImageDraw.Draw(certificate)
    ascent, descent = font.getmetrics()
    position = (
        x - round(draw.textlength(name, font=font)) // 2,
        y + (ascent - descent) // 2,
    )
    draw.text(position, name, font=font, fill="black", anchor="ls")  # left baseline
    add_qr_code(certificate, certificate_id, verify_url)

    png = io.BytesIO()
    certificate.save(png, "PNG")
    return png.getvalue()


def file_name(name: str, used: set[str]) -> str:
    """A file name for the name's certificate, numbered if it is already used: Priya_Patil_2."""
    base = re.sub(r"[^a-zA-Z0-9._-]", "", re.sub(r"\s+", "_", name))
    filename = f"{base}_Certificate.png"
    number = 1
    while filename in used:
        number += 1
        filename = f"{base}_{number}_Certificate.png"
    used.add(filename)
    return filename


def generate_certificates(
    template_file: BinaryIO, names: list[str], x: int, y: int, font_size: int, site_url: str
) -> bytes:
    """Create one certificate per name and return them as a ZIP file, all in memory."""
    template = load_template(template_file)
    font = load_font(font_size)

    zip_file = io.BytesIO()
    used = set()
    issued = []  # (ID, name) of every certificate made, saved to MySQL at the end
    with zipfile.ZipFile(zip_file, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in names:
            try:
                certificate_id = secrets.token_hex(4).upper()  # for example 3F9A1C2B
                verify_url = f"{site_url}/verify/{certificate_id}"
                png = create_certificate(template, name, x, y, font, certificate_id, verify_url)
                archive.writestr(file_name(name, used), png)
                issued.append((certificate_id, name))
            except Exception as e:
                print(f"Failed to generate certificate for {name}: {e}")

    if not used:
        raise RuntimeError("No certificates were generated.")
    database.save_certificates(issued)
    print(f"Generated {len(used)} certificates.")
    return zip_file.getvalue()
