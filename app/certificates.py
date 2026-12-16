import io
import re
import secrets
import zipfile
from dataclasses import dataclass, field
from typing import BinaryIO

import qrcode
from PIL import Image, ImageDraw, ImageFont

from app import database
from app.people import Person

# Arial Bold on Windows and macOS; Liberation Sans is its Linux equivalent.
FONT_FILES = ("arialbd.ttf", "Arial Bold.ttf", "LiberationSans-Bold.ttf")
# Regular Arial, for the certificate ID under the QR code.
ID_FONT_FILES = ("arial.ttf", "Arial.ttf", "LiberationSans-Regular.ttf")


class CertificateError(Exception):
    """The uploaded files cannot be turned into certificates."""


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


@dataclass
class Certificate:
    id: str  # for example 3F9A1C2B
    name: str
    email: str
    filename: str
    status: str = ""  # "sent" or "failed" once it has been emailed


@dataclass
class Batch:
    """Certificates made together, with what is needed to draw them again for emailing."""
    template: Image.Image
    x: int
    y: int
    font: ImageFont.FreeTypeFont
    site_url: str
    id: str = field(default_factory=lambda: secrets.token_urlsafe(16))
    certificates: list[Certificate] = field(default_factory=list)
    owner: str = ""  # the session of the visitor who made them
    sending: bool = False
    error: str = ""  # why sending stopped early, if it did

    def draw(self, certificate: Certificate) -> bytes:
        verify_url = f"{self.site_url}/verify/{certificate.id}"
        return create_certificate(
            self.template, certificate.name, self.x, self.y, self.font, certificate.id, verify_url
        )


def generate_certificates(
    template_file: BinaryIO, people: list[Person], x: int, y: int, font_size: int, site_url: str
) -> tuple[bytes, Batch]:
    """Create one certificate per person, all in memory. Return them as a ZIP file and as a batch."""
    batch = Batch(load_template(template_file), x, y, load_font(font_size), site_url)

    zip_file = io.BytesIO()
    used = set()
    with zipfile.ZipFile(zip_file, "w", zipfile.ZIP_DEFLATED) as archive:
        for person in people:
            try:
                certificate = Certificate(
                    secrets.token_hex(4).upper(), person.name, person.email, file_name(person.name, used)
                )
                archive.writestr(certificate.filename, batch.draw(certificate))
                batch.certificates.append(certificate)
            except Exception as e:
                print(f"Failed to generate certificate for {person.name}: {e}")

    if not batch.certificates:
        raise RuntimeError("No certificates were generated.")
    database.save_certificates([(c.id, c.name) for c in batch.certificates])
    print(f"Generated {len(batch.certificates)} certificates.")
    return zip_file.getvalue(), batch
