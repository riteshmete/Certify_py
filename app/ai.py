"""AI helpers: Gemini finds where the name goes and a style for it, Groq cleans up names and drafts the email."""

import csv
import io
import json
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types
from groq import Groq
from PIL import Image
from pydantic import BaseModel

from app.design import COLOR, DEFAULT_FONT, FONTS, MAX_FONT_SIZE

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
    font: str
    color: str


DETECT_PROMPT = f"""This is a certificate template. Find the empty line or space where the
recipient's name should be written. Give the box that a printed name should fill there:
as wide as the empty space, as tall as the letters, sitting just above any line.
Use a 0-1000 scale for the coordinates. If there is no place for a name, set found to false.

Also choose how the name should look, to suit the template's own lettering and colours:
- font: exactly one of these names: {"; ".join(f"{font.name} ({font.style})" for font in FONTS.values())}.
- color: as #RRGGBB. Prefer a colour already used in the template, but it must be easy to
  read on the background where the name goes."""


MODEL = "gemini-3.5-flash"  # accurate and quicker than newer models on the free tier


def detect_name_position(image: Image.Image) -> dict | None:
    """Return where the name goes, in the image's pixels, and how it should look. None if not found."""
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
        "font_size": min(max(round((box.ymax - box.ymin) * height / 1000), 1), MAX_FONT_SIZE),
        "name_width": max(round((box.xmax - box.xmin) * width / 1000), 1),
        # Don't trust the AI to stick to the list or the format.
        "font": box.font if box.font in FONTS else DEFAULT_FONT,
        "color": box.color.lower() if COLOR.fullmatch(box.color) else "#000000",
    }


# ---------- Groq: clean up the names in a CSV ----------

GROQ_MODEL = "openai/gpt-oss-120b"

CLEAN_PROMPT = """Below is a CSV file of people who should get a certificate. The first column is a row number.
Return the full name of every person, with their row number, as JSON:
{"people": [{"row": 1, "name": "..."}, {"row": 2, "name": "..."}]}
- Find the column that holds names, even if it is not the first one after the row number.
- Write each name with normal capitals, for example "priya PATIL" becomes "Priya Patil".
- Remove titles such as Mr, Mrs, Dr. Join first and last name columns if they are separate.
- Skip the header, blank rows and rows with no name.
- Keep every person, even if the same name appears twice: they may be different people.
- Do not change the spelling of any name.

CSV:
"""


def ask_groq(prompt: str) -> dict:
    response = Groq().chat.completions.create(
        model=GROQ_MODEL,
        response_format={"type": "json_object"},
        messages=[{"role": "user", "content": prompt}],
    )
    return json.loads(response.choices[0].message.content)


def clean_names(rows: list[list[str]]) -> dict[int, str]:
    """Ask Groq for clean names from the CSV's rows, as {row number: name}."""
    csv_text = io.StringIO()
    csv.writer(csv_text).writerows([number, *row] for number, row in enumerate(rows))
    people = ask_groq(CLEAN_PROMPT + csv_text.getvalue())["people"]

    # Safety check: keep only names whose words really are in that row, so the AI can't
    # invent a name or give someone a name (and so a certificate) from another row.
    names = {}
    for person in people:
        number, name = int(person["row"]), " ".join(person["name"].split())
        if name and 0 <= number < len(rows):
            text = " ".join(rows[number]).lower()
            if all(word.lower() in text for word in name.split()):
                names[number] = name
    return names


# ---------- Groq: draft the email ----------

DRAFT_PROMPT = """Write a short email that goes out with a certificate attached.
The same email is sent to everyone, so write {name} where the person's name goes.
Return JSON: {"subject": "...", "message": "..."}
- Start the message with a greeting that uses {name}. Use no other placeholder.
- Write 2 to 4 sentences in plain text, then a sign-off from the organisers.
- Say that the certificate is attached.
- Use only the details below. Do not invent dates, results, names or links.

"""


def draft_email(event: str, tone: str) -> dict[str, str]:
    """Ask Groq for the email's subject and message."""
    draft = ask_groq(DRAFT_PROMPT + json.dumps({"event": event, "tone": tone}, ensure_ascii=False))
    subject, message = draft["subject"].strip(), draft["message"].strip()
    if not subject or "{name}" not in message:
        raise ValueError("The draft has no subject or no {name}.")
    return {"subject": subject, "message": message}


def default_email(event: str) -> dict[str, str]:
    """The email to start from when Groq isn't available."""
    return {
        "subject": f"Your certificate for {event}",
        "message": f"Hi {{name}},\n\nThank you for taking part in {event}. "
                   "Your certificate is attached.\n\nBest wishes,\nThe organisers",
    }
