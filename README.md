# Certify (Python)

A FastAPI version of Certify. Upload a certificate template image and a CSV of
participant names, place the name on the preview, and download one PNG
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
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
```

Open http://localhost:8000. The home page leads to the studio (`/view`), where certificates are made
in five steps, and to the page for checking a certificate (`/verify`).

## AI features (optional)

Put your keys in a `.env` file in the project folder (it is not committed to Git):

```text
GEMINI_API_KEY=your-gemini-key
GROQ_API_KEY=your-groq-key
```

Get them free at https://aistudio.google.com/apikey and https://console.groq.com/keys.
Restart the app after changing `.env`.

- **Find position and style (Gemini):** after choosing a template, click
  **Find position and style with AI**. Gemini suggests where the name goes, its size, a
  colour and one of the app's fonts. You can change all of it. Only the template image is sent.
- **Clean up names (Groq):** when generating, Groq finds the name column, fixes
  capitals, removes titles and blank rows, and joins first/last name
  columns. Names that aren't in their CSV row are dropped, so it can't invent anyone.
  This sends the CSV to Groq with the emails removed. Without a key, or if Groq fails, the "Name" column or the first column is used.

Without the keys, everything else works as before.

## Designing the certificate

The preview shows the longest name from the CSV, once checked, as it will look.

- **Name:** click or drag on the preview to place it. Choose one of 7 fonts, a size and a colour.
- **Long names:** names wider than the dashed box are made smaller to fit. Change the
  box's width with **Space for the name**.
- **QR code and ID:** choose Yes to add them, then drag the code where you want it and set its size.

The fonts are in `app/static/fonts`, with their licences (SIL Open Font License), so
certificates look the same on every computer. They cover Latin letters only: names in
Hindi, Marathi and other scripts don't display properly yet. To add a font, put its file
there and add a line to `FONTS` in `app/models/design.py`.

The browser remembers the last design (font, size, colour, positions, and whether there is a
QR code) and uses it for the next template, scaled to its size. **Start fresh** in the
Name style step forgets it. Templates, names and emails are not remembered.

## Checking names and emails

The People step has a sample CSV to download (`app/static/sample.csv`). After you choose
your CSV, the page shows who will get a certificate. Click a person to see
their name on the preview. You can edit the table, and add or remove people; **Generate certificates**
uses exactly what is in it. Missing or wrong emails are shown in red. People with the
same name get numbered files, for example `Priya_Patil_2_Certificate.png`.

## Emailing certificates (optional)

If the CSV has emails, the page asks after generating whether you also want to email the
certificates. **No** changes nothing: you already have the ZIP. **Yes** asks you to sign in
with Google, and the emails are sent from your own Gmail.

### Setup

In [Google Cloud](https://console.cloud.google.com), create a project, turn on the Gmail API,
set up the consent screen and create an OAuth client of type **Web application**. Then add to
`.env` and restart:

```text
GOOGLE_CLIENT_ID=your-client-id
GOOGLE_CLIENT_SECRET=your-client-secret
GOOGLE_REDIRECT_URI=http://localhost:8000/auth/google/callback
SITE_URL=https://your-site.example.com
```

- `GOOGLE_REDIRECT_URI` must be exactly the same as an **Authorised redirect URI** of the
  client, and the app must run on the same port. The page moves from `127.0.0.1` to
  `localhost` by itself if needed.
- `SITE_URL` is optional: the public address to put in the QR codes.
- While the Google project is in testing mode, only the test users you add to it (up to
  100) can sign in. To let everyone in, the app must be verified by Google.

Without the `GOOGLE_` settings, the question isn't shown and everything else works.

### Sending

1. Enter the event name and click **Write message with AI**. Groq writes one message
   for everyone, and `{name}` becomes each person's name. You can edit it, or write your own.
2. Click **Send test to myself** to email one certificate to your own address.
3. Click **Send** and confirm. If some fail, the button changes to **Retry** and emails
   only the people who haven't been sent theirs.

"Sent" means Gmail accepted the email. If an address doesn't exist, the bounce usually
arrives in your Gmail inbox later. Gmail limits how many emails you can send a day
(about 500 for personal accounts).

### Privacy

Certify asks Google only to see your email address and to send email, not to read it. The
permission is kept in memory, never saved, and lasts about an hour. **Sign out** cancels it.
Only the browser that made the certificates can email them.

Each visitor's last certificates stay in memory for emailing (20 visitors at most). After
restarting the app, generate them again to email them; this makes new IDs and doesn't know
who was already emailed. The `emails` table in MySQL keeps that record. Run the app with a
single worker.

## Certificate ID and QR code

If you choose Yes, every certificate gets a short ID and a QR code. The ID, name and
date are saved in MySQL. If you choose No, nothing is saved, MySQL isn't needed to generate,
and the certificates can't be checked online later. Scanning the QR code opens `/verify/<ID>`, which
says whether the certificate is genuine.

For QR codes, MySQL must be running. Add your login to `.env`; the `certify` database and its
`certificates` table are created automatically the first time:

```text
MYSQL_HOST=localhost
MYSQL_USER=root
MYSQL_PASSWORD=your-mysql-password
MYSQL_DATABASE=certify
```

The QR code links to `SITE_URL` if it is set, or else the address the app was opened at. On `localhost` it only
works on the same computer; once the app is hosted online, it works anywhere.

### Using Azure for the database

Create an **Azure Database for MySQL Flexible Server**. Keep public access on and add a
firewall rule for the address your app connects from. Then use its details in the `MYSQL_` settings:

```text
MYSQL_HOST=your-server.mysql.database.azure.com
MYSQL_USER=your-admin-name
MYSQL_PASSWORD=your-azure-password
MYSQL_DATABASE=certify
```

Azure only accepts encrypted connections. The app makes one by itself.

## Usage limits

One batch can have up to 200 people, and a template can be up to 10 MB and 2500 pixels on its
longest side. These keep the app quick and stop one visitor from using all its memory.

To protect your Gemini and Groq quota, each visitor can only do so much:

| | Per minute | Per day | Everyone, per day |
|---|---|---|---|
| Find position and style (Gemini) | 5 | 30 | 200 |
| Clean names, write message (Groq) | 10 | 100 | 800 |
| Generate certificates | 10 | 200 | 5000 |

Over Groq's daily limit, the app carries on without AI. Change the numbers in
`app/core/limits.py` (the template's limits are in `script.js` too). Restarting the app resets the counts.

Visitors are told apart by IP address. If your host puts a proxy in front of the app, set
`FORWARDED_ALLOW_IPS` to the proxy's address, or all visitors will share one limit.

## CSV format

Without Groq, the first row is a header and the first column of each following
row is the name, unless another column is called "Name". Emails are optional.

```csv
Name,Email
Aarav Sharma,aarav@example.com
Priya Patil,priya@example.com
```

## Endpoints

- `GET /` shows the home page, and `GET /view` the studio.
- `GET /verify` asks for a certificate ID.
- `POST /save` takes `template`, `csv`, `nameX`, `nameY`, `fontSize`, and optionally `font`,
  `color` (`#rrggbb`), `nameWidth`, `qr` (with `qrX`, `qrY` and `qrSize`) and `people`
  (JSON, `[{"name": "...", "email": "..."}]`). It returns the ZIP, with the batch's ID in the
  `X-Batch-ID` header. No files are saved on disk.
- `GET /fonts` returns the fonts to choose from.
- `POST /people` takes `csv` and returns the names and emails that will be used.
- `POST /draft` takes `event` and `tone` and returns an email `subject` and `message`.
- `GET /batches/<ID>` returns who has been emailed.
- `POST /batches/<ID>/test` and `POST /batches/<ID>/send` take `subject` and `message`,
  and send a test or start sending to everyone. They need a Google sign-in.
- `GET /auth/google/login`, `/auth/google/callback` and `/auth/google/account`, and
  `POST /auth/google/logout` handle the Google sign-in.
- `POST /detect` takes `template` and returns the suggested `x`, `y`, `font_size`,
  `name_width`, `font` and `color`.
- `GET /verify/<ID>` shows whether a certificate ID is genuine.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

## Structure

```text
app/
  main.py                starts the app and adds the routes
  api/
    deps.py              checks shared by several routes: usage limits, sign-in
    layout.py            the frame of the verify and sign-in pages
    routes/
      pages.py           /, /view, /verify
      certificates.py    /save, /detect, /people, /fonts
      emails.py          /draft, /batches
      auth.py            /auth/google
  core/
    config.py            where the project's files are
    limits.py            usage limits
  db/
    database.py          saves certificate IDs, and who was emailed, in MySQL
  models/
    design.py            the fonts, and where the name and QR code go
  services/
    people.py            reads names and emails from the CSV
    certificates.py      images, ZIP
    ai.py                Gemini position and style, Groq name cleanup and email draft
    google.py            Google sign-in, sends email from the visitor's Gmail
    mailer.py            emails a batch in the background
  static/                home.html, index.html (the studio), CSS, JavaScript and fonts
tests/
  test_app.py
  test_email.py          uses a simulated Google, so it sends nothing
  test_ai.py             uses simulated AI, so it costs nothing
  conftest.py
```
