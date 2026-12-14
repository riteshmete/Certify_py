# Certify (Python)

A FastAPI version of Certify. Upload a certificate template image and a CSV of
participant names, click where the name should go, and download one PNG
certificate per person as `certificates.zip`.

## Technology

Python 3.10+, FastAPI, Uvicorn, Pillow, qrcode, MySQL, Gemini and Groq for the optional AI features, and plain HTML/CSS/JavaScript.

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
  capitals, removes titles and blank rows, and joins first/last name
  columns. Names that aren't in the CSV are dropped, so it can't invent anyone.
  This sends the CSV to Groq. Without a key, or if Groq fails, the first column is used.

Without the keys, everything else works as before.

## Checking names

After choosing the CSV, click **Check names** to see the names that will be used
(cleaned by Groq if its key is set). You can edit the list; **Generate Certificates**
uses exactly what is in the box. People with the same name get numbered files,
for example `Priya_Patil_2_Certificate.png`.

## Certificate ID and QR code

Every certificate gets a short ID and a QR code in its bottom-right corner. The ID,
name and date are saved in MySQL. Scanning the QR code opens `/verify/<ID>`, which
says whether the certificate is genuine.

MySQL must be running. Add your login to `.env`; the `certify` database and its
`certificates` table are created automatically the first time:

```text
MYSQL_HOST=localhost
MYSQL_USER=root
MYSQL_PASSWORD=your-mysql-password
MYSQL_DATABASE=certify
```

The QR code links to the address the app was opened at. On `localhost` it only
works on the same computer; once the app is hosted online, it works anywhere.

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
- `POST /save` takes `template`, `csv`, `nameX`, `nameY`, `fontSize` and optionally `names`
  (one per line, from **Check names**), and returns the ZIP. Nothing is saved on disk.
- `POST /names` takes `csv` and returns the names that will be used.
- `POST /detect` takes `template` and returns the AI-detected `x`, `y` and `font_size`.
- `GET /verify/<ID>` shows whether a certificate ID is genuine.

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
  database.py        saves certificate IDs in MySQL for the verify page
  static/
    index.html
    style.css
    script.js
tests/
  test_app.py
  test_ai.py         uses simulated AI, so it costs nothing
  conftest.py
```
