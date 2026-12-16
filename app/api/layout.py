"""The shared frame of the small pages: verifying a certificate, and the sign-in popup."""

FONTS_URL = (
    "https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700"
    "&amp;family=Source+Code+Pro:wght@500&amp;display=swap"
)
HEADER = """<header class="top"><a class="brand" href="/"><img src="/static/logo.svg" alt="" width="20" height="20">certify.</a>
<nav aria-label="Main"><a href="/">Home</a><a href="/view">Studio</a></nav>
<span class="aside">No account needed</span></header>"""


def card_page(title: str, card: str, header: str = HEADER) -> str:
    """A page with one card in the middle. Text from users must already be escaped."""
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{title}</title>
<link rel="icon" href="/static/logo.svg"><link rel="stylesheet" href="{FONTS_URL}">
<link rel="stylesheet" href="/static/style.css"></head>
<body class="card-page">{header}<main><div class="card">{card}</div></main></body></html>"""
