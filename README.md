<div align="center">

<img src="app/static/logo.svg" alt="" width="64">

# Certify

**Make, send and verify certificates in bulk, from one template and a CSV of names.**

[**Live demo**](https://certify-ritesh-acd5a4anhrg6bub3.centralindia-01.azurewebsites.net)

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![MySQL](https://img.shields.io/badge/MySQL-4479A1?logo=mysql&logoColor=white)
![JavaScript](https://img.shields.io/badge/JavaScript-F7DF1E?logo=javascript&logoColor=black)
![Azure](https://img.shields.io/badge/Hosted_on-Azure-0078D4)

<img src="docs/studio.png" alt="The Certify studio: a live certificate preview beside the five steps" width="900">

</div>

## Features

- **Live preview:** drag the name and QR code into place,  and choose the font, size and colour.
- **Bulk generation:** up to 200 certificates at a time, downloaded as one ZIP. Long names shrink to fit.
- **AI help:** Gemini suggests where the name goes and how it looks. Groq tidies names and drafts the email.
- **Email from your own Gmail:** sign in with Google, send a test, follow the progress and retry failures.
  Certify can't read your inbox.
- **Online verification:** each certificate can have its own ID and QR code, so anyone can check it is genuine.

| Home | Verification |
|:---:|:---:|
| <img src="docs/home.png" alt="Home page"> | <img src="docs/verify.png" alt="A genuine certificate's verification page"> |

## Tech stack

| Part | Technology |
|---|---|
| Backend | Python, FastAPI, Pillow, qrcode |
| Frontend | HTML, CSS, JavaScript |
| Database | MySQL |
| AI | Google Gemini, Groq |
| Email and sign-in | Gmail API, Google OAuth 2.0 with PKCE |
| Hosting | Azure App Service, Azure Database for MySQL, GitHub Actions |
| Tests | pytest |

## Getting started

You need Python 3.12. MySQL is needed only for QR codes and verification.

```powershell
git clone https://github.com/riteshmete/Certify_py.git
cd Certify_py
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

Create a `.env` file in the project folder with the parts you want to use:

```ini
# QR codes and verification (the database and tables are created for you)
MYSQL_HOST=localhost
MYSQL_USER=root
MYSQL_PASSWORD=your-password
MYSQL_DATABASE=certify

# AI
GEMINI_API_KEY=your-key
GROQ_API_KEY=your-key

# Sending from Gmail
GOOGLE_CLIENT_ID=your-client-id
GOOGLE_CLIENT_SECRET=your-client-secret
GOOGLE_REDIRECT_URI=http://localhost:8000/auth/google/callback

# Once hosted, the public address for QR codes
# SITE_URL=https://your-site.example.com
```

For Gmail, turn on the Gmail API in [Google Cloud](https://console.cloud.google.com) and create an
OAuth client with the same redirect address.

Start the app and open http://localhost:8000:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
```

Run the tests, which use a simulated Google and AI:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

## CSV format

Only names are required. Add emails to send the certificates.

```csv
Name,Email
Priya Patil,priya@example.com
Rohan Pawar,rohan@example.com
```

## Project structure

```text
app/
├── main.py           Starts the app
├── api/
│   ├── routes/       Pages, certificates, emails and sign-in
│   ├── deps.py       Checks shared by the routes
│   └── layout.py     Frame of the verify and sign-in pages
├── core/             Paths and usage limits
├── db/               MySQL
├── models/           Fonts and certificate design
├── services/         CSV, images, AI, Google and email
└── static/           HTML, CSS, JavaScript and fonts
docs/                 Screenshots
tests/                Automated tests
```

With the app running, its API is documented at `/docs`.

## Good to know

- **One process only:** sign-ins and recent batches are kept in memory, so run a single worker.
- **Gmail access:** until Google verifies the app, only its registered test users can send emails.
- **AI and your data:** with a Groq key, the CSV is sent to Groq without its emails. Gemini gets only the template.
- **Languages:** names must use Latin letters for now.
