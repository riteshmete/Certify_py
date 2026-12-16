# Certify (Python)

A FastAPI version of Certify. Upload a certificate template image and a CSV of
participant names, click where the name should go, and download one PNG
certificate per person as `certificates.zip`. You can also email each person theirs.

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
  columns. Names that aren't in their CSV row are dropped, so it can't invent anyone.
  This sends the CSV to Groq with the emails removed. Without a key, or if Groq fails, the "Name" column or the first column is used.

Without the keys, everything else works as before.

## Checking names and emails

After choosing the CSV, click **Check names and emails** to see who will get a
certificate. You can edit the table, and add or remove people; **Generate Certificates**
uses exactly what is in it. Missing or wrong emails are shown in red. People with the
same name get numbered files, for example `Priya_Patil_2_Certificate.png`.

## Emailing certificates (optional)

If the CSV has emails, an email form appears after you generate. Add these to `.env`
and restart:

```text
GMAIL_ADDRESS=you@gmail.com
GMAIL_APP_PASSWORD=your-16-letter-app-password
SEND_PASSWORD=choose-a-long-password
SITE_URL=https://your-site.example.com
```

- `GMAIL_APP_PASSWORD` comes from https://myaccount.google.com/apppasswords (the
  account needs 2-Step Verification). Your normal Gmail password won't work.
- `SEND_PASSWORD` is one you make up. The page asks for it before sending, so that
  other visitors can't send emails from your account.
- `SITE_URL` is optional: the public address to put in the QR codes.

Then, on the page:

1. Enter the event name and click **Write message with AI**. Groq writes one message
   for everyone, and `{name}` becomes each person's name. You can edit it, or write your own.
2. Click **Send test to myself** to email one certificate to your own Gmail address.
3. Click **Send** and confirm. If some fail, the button changes to **Retry** and emails
   only the people who haven't been sent theirs.

"Sent" means Gmail accepted the email. If an address doesn't exist, the bounce usually
arrives in your Gmail inbox later. Gmail limits how many emails you can send a day
(about 500 for personal accounts).

The last 5 batches stay in memory for emailing. After restarting the app, generate the
certificates again to email them; this makes new IDs and doesn't know who was already
emailed. The `emails` table in MySQL keeps that record. Run the app with a single worker.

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

The QR code links to `SITE_URL` if it is set, or else the address the app was opened at. On `localhost` it only
works on the same computer; once the app is hosted online, it works anywhere.

## CSV format

Without Groq, the first row is a header and the first column of each following
row is the name, unless another column is called "Name". Emails are optional.

```csv
Name,Email
Aarav Sharma,aarav@example.com
Priya Patil,priya@example.com
```

## Endpoints

- `GET /view` shows the form.
- `POST /save` takes `template`, `csv`, `nameX`, `nameY`, `fontSize` and optionally `people`
  (JSON, `[{"name": "...", "email": "..."}]`), and returns the ZIP, with the batch's ID in the
  `X-Batch-ID` header. No files are saved on disk.
- `POST /people` takes `csv` and returns the names and emails that will be used.
- `POST /draft` takes `event` and `tone` and returns an email `subject` and `message`.
- `GET /batches/<ID>` returns who has been emailed.
- `POST /batches/<ID>/test` and `POST /batches/<ID>/send` take `subject`, `message` and
  `password`, and send a test or start sending to everyone.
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
  people.py          reads names and emails from the CSV
  certificates.py    images, ZIP
  mailer.py          sends the emails through Gmail
  ai.py              Gemini name detection, Groq name cleanup and email draft
  database.py        saves certificate IDs in MySQL and who was emailed in MySQL
  static/
    index.html
    style.css
    script.js
tests/
  test_app.py
  test_email.py      uses a simulated Gmail, so it sends nothing
  test_ai.py         uses simulated AI, so it costs nothing
  conftest.py
```
