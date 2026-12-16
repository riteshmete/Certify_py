"""Signs visitors in with Google, and sends email from their own Gmail.

Google gives the app a token that lasts about an hour and can only send email, not read it.
Tokens are kept in memory, never saved.
"""

import base64
import hashlib
import os
import secrets
import threading
import time
from dataclasses import dataclass
from email.message import EmailMessage
from email.policy import SMTP
from urllib.parse import urlencode

import requests

SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"
LOGIN_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
USER_URL = "https://openidconnect.googleapis.com/v1/userinfo"
SEND_URL = "https://gmail.googleapis.com/upload/gmail/v1/users/me/messages/send?uploadType=media"
LOGIN_TIME = 10 * 60  # seconds a visitor has to finish signing in


class GoogleError(Exception):
    """Google refused something; the message says what to do."""


class BadAddress(GoogleError):
    """Gmail refused this recipient, but others may work."""


class SignInAgain(GoogleError):
    """The permission has run out or was taken back."""


@dataclass
class Account:
    email: str
    token: str
    expires: float


@dataclass
class Login:
    """A sign-in that has started but not finished."""
    session: str
    verifier: str
    expires: float


accounts: dict[str, Account] = {}  # session: the Google account signed in there
logins: dict[str, Login] = {}  # state: the sign-in it belongs to
lock = threading.Lock()


def is_set_up() -> bool:
    return all(os.getenv(key) for key in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REDIRECT_URI"))


def forget_expired() -> None:
    with lock:
        for store in (accounts, logins):
            for key in [key for key, value in store.items() if value.expires < time.time()]:
                del store[key]


def find_account(session: str) -> Account | None:
    forget_expired()
    return accounts.get(session)


def start_login(session: str) -> str:
    """Return the Google address where the visitor signs in."""
    forget_expired()
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    with lock:
        logins[state] = Login(session, verifier, time.time() + LOGIN_TIME)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return LOGIN_URL + "?" + urlencode({
        "client_id": os.environ["GOOGLE_CLIENT_ID"],
        "redirect_uri": os.environ["GOOGLE_REDIRECT_URI"],
        "response_type": "code",
        "scope": f"openid email {SEND_SCOPE}",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",
    })


def finish_login(session: str, state: str, code: str) -> Account:
    """Swap the code Google sent back for a token, and remember the account."""
    forget_expired()
    with lock:
        login = logins.pop(state, None)  # each sign-in works only once
    # The same browser must start and finish, so nobody can be signed in to someone else's account.
    if not login or not secrets.compare_digest(login.session.encode(), session.encode()):
        raise GoogleError("This sign-in has expired. Close this window and try again.")
    try:
        response = requests.post(TOKEN_URL, timeout=30, data={
            "client_id": os.environ["GOOGLE_CLIENT_ID"],
            "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
            "redirect_uri": os.environ["GOOGLE_REDIRECT_URI"],
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": login.verifier,
        })
        token = response.json()
        if not response.ok:
            print(f"Google sign-in failed: {response.status_code} {token.get('error')}")
            raise GoogleError("Google sign-in failed. Check the GOOGLE_ settings in .env.")
        if SEND_SCOPE not in token.get("scope", "").split():
            raise GoogleError("Certify wasn't allowed to send email. Try again and tick the box for sending email.")
        user = requests.get(USER_URL, timeout=30, headers={"Authorization": f"Bearer {token['access_token']}"})
        user.raise_for_status()
        account = Account(user.json()["email"], token["access_token"], time.time() + token["expires_in"] - 60)
    except (requests.RequestException, KeyError, ValueError) as e:
        print(f"Google sign-in failed: {type(e).__name__}")
        raise GoogleError("Couldn't reach Google. Try again in a minute.") from e
    with lock:
        accounts[session] = account
    return account


def sign_out(session: str) -> None:
    """Forget the account and tell Google to cancel the permission."""
    with lock:
        account = accounts.pop(session, None)
    if account:
        try:
            requests.post(REVOKE_URL, data={"token": account.token}, timeout=10)
        except requests.RequestException as e:
            print(f"Couldn't cancel the Google permission: {type(e).__name__}")


def send(account: Account, email: EmailMessage) -> None:
    """Send the email from the account's Gmail."""
    try:
        response = requests.post(
            SEND_URL, data=email.as_bytes(policy=SMTP), timeout=60,
            headers={"Authorization": f"Bearer {account.token}", "Content-Type": "message/rfc822"},
        )
    except requests.RequestException as e:
        print(f"Gmail error: {type(e).__name__}")
        raise GoogleError(
            "The connection to Gmail was lost. The last email may have been sent: check your Sent folder first."
        ) from e
    if response.ok:
        return

    print(f"Gmail error: {response.status_code} {response.text[:500]}")
    reason = response.text.lower()
    if response.status_code == 401:
        raise SignInAgain("Your Google sign-in has ended. Sign in again to continue.")
    if response.status_code == 400 and "to header" in reason:
        raise BadAddress("Gmail refused this address.")
    if "accessnotconfigured" in reason or "service_disabled" in reason:
        raise GoogleError("The Gmail API isn't turned on in the Google Cloud project.")
    if response.status_code == 429 or "limitexceeded" in reason:
        raise GoogleError("You have reached a Gmail sending limit. Try again later, or tomorrow.")
    raise GoogleError("Gmail refused to send. Try again later.")
