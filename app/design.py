"""How certificates look: the fonts to choose from, and where the name and QR code go."""

import re
from dataclasses import dataclass
from pathlib import Path

from PIL import ImageFont

FONT_DIR = Path(__file__).parent / "static" / "fonts"
COLOR = re.compile(r"#[0-9a-fA-F]{6}")
MAX_FONT_SIZE = 200


def load_font_file(file: str, size: int) -> ImageFont.FreeTypeFont:
    # The basic layout spaces letters the same way on every computer, and matches the page's preview.
    return ImageFont.truetype(str(FONT_DIR / file), size, layout_engine=ImageFont.Layout.BASIC)


@dataclass
class Font:
    name: str
    file: str
    style: str

    def __post_init__(self):
        # The height of a capital letter, compared to the font size. Used to centre names on their line.
        self.cap_height = -load_font_file(self.file, 1000).getbbox("H", anchor="ls")[1] / 1000

    def load(self, size: int) -> ImageFont.FreeTypeFont:
        return load_font_file(self.file, size)


FONTS = {font.name: font for font in (
    Font("Lato", "Lato-Bold.ttf", "clean and simple"),
    Font("Poppins", "Poppins-SemiBold.ttf", "modern and round"),
    Font("Crimson Text", "CrimsonText-SemiBold.ttf", "classic book style"),
    Font("Marcellus", "Marcellus-Regular.ttf", "elegant Roman capitals"),
    Font("Cinzel Decorative", "CinzelDecorative-Bold.ttf", "ornate capitals"),
    Font("Great Vibes", "GreatVibes-Regular.ttf", "flowing handwriting"),
    Font("Alex Brush", "AlexBrush-Regular.ttf", "brush handwriting"),
)}
DEFAULT_FONT = "Lato"


@dataclass
class QrCode:
    """The white box with the QR code and the ID. Sizes are in the template's pixels."""
    x: int  # centre of the box
    y: int
    size: int  # width of the box


@dataclass
class Design:
    x: int  # centre of the name
    y: int
    font_size: int
    font: str = DEFAULT_FONT
    color: str = "#000000"
    name_width: int = 0  # longer names are shrunk to fit this; 0 means only the template's edges matter
    qr: QrCode | None = None  # None: no QR code and no ID
