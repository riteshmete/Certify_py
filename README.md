# Certify (Python)

A FastAPI version of Certify. Upload a certificate template image and a CSV of
participant names, click where the name should go, and download one PNG
certificate per person as `certificates.zip`.

## Technology

Python 3.10+, FastAPI, Uvicorn, Pillow, Gemini and Groq for the optional AI features, and plain HTML/CSS/JavaScript.

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

## Run

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8080
```

Open http://localhost:8080/view

## AI features (optional)

Put your keys in a `.env` file in the project folder (it is not committed to Git):

```text
GEMINI_API_KEY=your-gemini-key
GROQ_API_KEY=your-groq-key
```

Get them free at https://aistudio.google.com/apikey and https://console.groq.com/keys.
Restart the app after changing `.env`.

- **Detect name position (Gemini):** after choosing a template, click
  **Detect name position with AI**. Gemini fills in X, Y and the font size; click
  the preview to adjust. Only the template image is sent.
- **Clean up names (Groq):** when generating, Groq finds the name column, fixes
  capitals, removes titles, blank rows and duplicates, and joins first/last name
  columns. Names that aren't in the CSV are dropped, so it can't invent anyone.
  This sends the CSV to Groq. Without a key, or if Groq fails, the first column is used.

Without the keys, everything else works as before.

## CSV format

Without Groq, the first row is a header and the first column of each following
row is the name. Quoted fields and commas inside a name are not supported.

```csv
Name
Aarav Sharma
Priya Patil
```

## Endpoints

- `GET /view` shows the form.
- `POST /save` takes `template`, `csv`, `nameX`, `nameY` and `fontSize`, and returns the ZIP.

Generated files are also kept in `certificate_output/`.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

## Structure

```text
app/
  main.py            web app: /view, /save, /detect, input checks
  certificates.py    CSV, images, ZIP
  ai.py              Gemini name detection, Groq name cleanup
  static/
    index.html
    style.css
    script.js
tests/
  test_app.py
  test_ai.py         uses simulated AI, so it costs nothing
  conftest.py
```
