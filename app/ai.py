"""AI helpers: Gemini finds where the name goes, Groq cleans up the names in a CSV."""

import io
import json
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types
from groq import Groq
from PIL import Image
from pydantic import BaseModel

# Read GEMINI_API_KEY and GROQ_API_KEY from the .env file in the project folder.
load_dotenv(Path(__file__).parent.parent / ".env")


# ---------- Gemini: where should the name go? ----------

class NameBox(BaseModel):
    found: bool
    # The box the name's letters should fill, on a 0-1000 scale (Gemini's usual format).
    ymin: int
    xmin: int
    ymax: int
    xmax: int


DETECT_PROMPT = """This is a certificate template. Find the empty line or space where the
recipient's name should be written. Give the box that a printed name should fill there:
as wide as the empty space, as tall as the letters, sitting just above any line.
Use a 0-1000 scale for the coordinates. If there is no place for a name, set found to false."""


MODEL = "gemini-3.5-flash"  # accurate and quicker than newer models on the free tier


def detect_name_position(image: Image.Image) -> dict | None:
    """Return x, y and font size for the name in the image's pixels, or None if not found."""
    width, height = image.size

    # Send a smaller copy: the answer is on a 0-1000 scale, so the size doesn't matter.
    small = image.copy()
    small.thumbnail((2000, 2000))
    png = io.BytesIO()
    small.save(png, "PNG")

    client = genai.Client()  # keep it in a variable: the client closes once nothing uses it
    response = client.models.generate_content(
        model=MODEL,
        contents=[types.Part.from_bytes(data=png.getvalue(), mime_type="image/png"), DETECT_PROMPT],
        config=types.GenerateContentConfig(response_mime_type="application/json", response_schema=NameBox),
    )
    box = response.parsed
    if not box.found:
        return None

    # Convert from the 0-1000 scale to pixels: the centre of the box, and its height as the font size.
    return {
        "x": round((box.xmin + box.xmax) / 2 * width / 1000),
        "y": round((box.ymin + box.ymax) / 2 * height / 1000),
        "font_size": min(max(round((box.ymax - box.ymin) * height / 1000), 1), 200),
    }


# ---------- Groq: clean up the names in a CSV ----------

CLEAN_PROMPT = """Below is a CSV file of people who should get a certificate.
Return the full name of every person, in the order they appear, as JSON: {"names": ["...", "..."]}
- Find the column that holds names, even if it is not the first column.
- Write each name with normal capitals, for example "priya PATIL" becomes "Priya Patil".
- Remove titles such as Mr, Mrs, Dr. Join first and last name columns if they are separate.
- Skip the header, blank rows and rows with no name.
- Keep every person, even if the same name appears twice: they may be different people.
- Do not change the spelling of any name.

CSV:
"""


def clean_names(csv_text: str) -> list[str]:
    """Ask Groq for a clean list of names from the CSV."""
    response = Groq().chat.completions.create(
        model="openai/gpt-oss-120b",
        response_format={"type": "json_object"},
        messages=[{"role": "user", "content": CLEAN_PROMPT + csv_text}],
    )
    names = json.loads(response.choices[0].message.content)["names"]

    # Safety check: keep only names whose words really are in the CSV, so the AI can't invent one.
    text = csv_text.lower()
    return [name for name in names if all(word.lower() in text for word in name.split())]
