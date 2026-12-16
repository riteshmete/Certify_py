import io
import re
import secrets
import zipfile
from dataclasses import dataclass, field
from typing import BinaryIO

import qrcode
from PIL import Image, ImageDraw, ImageFont, ImageOps

from app.core.limits import MAX_TEMPLATE_MB, MAX_TEMPLATE_PIXELS
from app.db import database
from app.models.design import DEFAULT_FONT, FONTS, Design, QrCode
from app.services.people import Person

class CertificateError(Exception):
    """The uploaded files cannot be turned into certificates."""


def load_template(file: BinaryIO) -> Image.Image:
    if file.seek(0, io.SEEK_END) > MAX_TEMPLATE_MB * 1024 * 1024:
        raise CertificateError(f"The template is too big. Use an image of up to {MAX_TEMPLATE_MB} MB.")
    file.seek(0)
    try:
        image = Image.open(file)  # reads only the size; the pixels are read below
        if max(image.size) > MAX_TEMPLATE_PIXELS:
            raise CertificateError(
                f"The template is {image.width} × {image.height} pixels. "
                f"Use one of up to {MAX_TEMPLATE_PIXELS} pixels on its longest side."
            )
        # Phone photos can be stored sideways; browsers turn them upright, so do the same.
        image = ImageOps.exif_transpose(image).convert("RGBA")
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as e:
        raise CertificateError("Invalid template image.") from e

    # Transparent areas become black, as in the Java version.
    background = Image.new("RGBA", image.size, "black")
    return Image.alpha_composite(background, image).convert("RGB")


def fit_font(name: str, design: Design, template_width: int) -> ImageFont.FreeTypeFont:
    """The design's font, made smaller if the name is too wide for its space."""
    font = FONTS[design.font]
    space = 2 * min(design.x, template_width - design.x) * 0.95  # stay off the template's edges
    if design.name_width:
        space = min(space, design.name_width)
    size = design.font_size
    while size > 1 and font.load(size).getlength(name) > space:
        size = min(size - 1, int(size * space / font.load(size).getlength(name)))
    return font.load(max(size, 1))


def add_qr_code(certificate: Image.Image, place: QrCode, certificate_id: str, verify_url: str) -> None:
    """Add a white box with a QR code linking to the verify page, and the ID under it."""
    size = min(place.size, certificate.width, int(certificate.height / 1.14))
    box = Image.new("RGB", (size, round(size * 1.14)), "white")  # script.js draws the same shape
    box.paste(qrcode.make(verify_url).get_image().convert("RGB").resize((size, size), Image.Resampling.LANCZOS))
    ImageDraw.Draw(box).text(
        (size // 2, round(size * 1.04)), f"ID: {certificate_id}",
        font=FONTS[DEFAULT_FONT].load(max(round(size * 0.1), 1)), fill="black", anchor="mm",
    )
    # Keep the whole box on the template, or the code couldn't be scanned.
    left = min(max(place.x - box.width // 2, 0), certificate.width - box.width)
    top = min(max(place.y - box.height // 2, 0), certificate.height - box.height)
    certificate.paste(box, (left, top))


def create_certificate(
    template: Image.Image, design: Design, name: str, certificate_id: str, verify_url: str
) -> bytes:
    """Draw the name, and the QR code if the design has one. Return the certificate as PNG bytes."""
    certificate = template.copy()
    font = fit_font(name, design, certificate.width)
    baseline = design.y + round(FONTS[design.font].cap_height * font.size / 2)  # centres the capitals on y
    ImageDraw.Draw(certificate).text((design.x, baseline), name, font=font, fill=design.color, anchor="ms")
    if design.qr:
        add_qr_code(certificate, design.qr, certificate_id, verify_url)

    png = io.BytesIO()
    certificate.save(png, "PNG", compress_level=3)  # about twice as fast as the default, and little bigger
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
    design: Design
    site_url: str
    id: str = field(default_factory=lambda: secrets.token_urlsafe(16))
    certificates: list[Certificate] = field(default_factory=list)
    owner: str = ""  # the session of the visitor who made them
    sending: bool = False
    error: str = ""  # why sending stopped early, if it did

    def draw(self, certificate: Certificate) -> bytes:
        verify_url = f"{self.site_url}/verify/{certificate.id}"
        return create_certificate(self.template, self.design, certificate.name, certificate.id, verify_url)


def generate_certificates(
    template_file: BinaryIO, people: list[Person], design: Design, site_url: str
) -> tuple[bytes, Batch]:
    """Create one certificate per person, all in memory. Return them as a ZIP file and as a batch."""
    template = load_template(template_file)
    if not (0 < design.x < template.width and 0 < design.y < template.height):
        raise CertificateError("The name's position is outside the template.")
    batch = Batch(template, design, site_url)

    zip_file = io.BytesIO()
    used = set()
    with zipfile.ZipFile(zip_file, "w") as archive:  # PNGs are already compressed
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
    if design.qr:  # without a QR code and ID there is nothing to verify later
        database.save_certificates([(c.id, c.name) for c in batch.certificates])
    print(f"Generated {len(batch.certificates)} certificates.")
    return zip_file.getvalue(), batch
