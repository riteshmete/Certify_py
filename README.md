# Certify (Python)

A FastAPI version of Certify. Upload a certificate template image and a CSV of
participant names, click where the name should go, and download one PNG
certificate per person as `certificates.zip`.

## Technology

Python 3.10+, FastAPI, Uvicorn, Pillow, and plain HTML/CSS/JavaScript.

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

## CSV format

The first row is a header. The first column of each following row is the name.
Quoted fields and commas inside a name are not supported.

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
  main.py            web app: /view, /save, input checks
  certificates.py    CSV, images, ZIP
  static/
    index.html
    style.css
    script.js
tests/test_app.py
```
