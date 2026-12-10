"""Every HTTP request to adventofcode.com lives here."""
import logging
import time

import requests

from aoc.config import settings

log = logging.getLogger(__name__)

BASE_URL = "https://adventofcode.com"
MIN_INTERVAL = 3.0  # seconds between any two requests, to be nice to the server
TIMEOUT = 30

_last_request = 0.0


class ClientError(Exception):
    """A network action failed; the message is meant for the user."""


class TokenExpired(ClientError):
    """The website says we are not logged in: the session cookie is missing or expired."""


def _headers() -> dict:
    missing = [name for name, value in (("AOC_SESSION", settings.session),
                                        ("AOC_USER_AGENT", settings.user_agent)) if not value]
    if missing:
        raise ClientError(f"{' and '.join(missing)} not set: copy .env.example to .env and fill it in.")
    return {"User-Agent": settings.user_agent, "Cookie": f"session={settings.session}"}


def _throttle() -> None:
    global _last_request
    wait = _last_request + MIN_INTERVAL - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    _last_request = time.monotonic()


def check_logged_in(response: requests.Response, html: bool) -> None:
    """Raise TokenExpired if the response shows we are not logged in.

    These heuristics are not verified against the real site yet: tweak them here.
    """
    text = response.text
    # The input endpoint answers 400 "Puzzle inputs differ by user. Please log in to get your puzzle input."
    if response.status_code == 400 and ("log in" in text or "Puzzle inputs differ by user" in text):
        raise TokenExpired("Not logged in: the session cookie is missing or expired.")
    # Logged-in pages always show a logout link
    if html and response.status_code == 200 and "/auth/logout" not in text:
        raise TokenExpired("Not logged in: the session cookie is missing or expired.")


def _request(method: str, path: str, html: bool, data: dict | None = None) -> str:
    headers = _headers()
    url = f"{BASE_URL}{path}"
    _throttle()
    log.info(f"{method} {path}")
    try:
        response = requests.request(method, url, headers=headers, data=data, timeout=TIMEOUT)
    except requests.RequestException as e:
        raise ClientError(f"Network error: {e}") from e
    check_logged_in(response, html)
    if response.status_code == 404:
        raise ClientError(f"{url} not found (not unlocked yet?)")
    if response.status_code != 200:
        raise ClientError(f"HTTP {response.status_code} from {url}")
    return response.text


def fetch_puzzle(year: int, day: int) -> str:
    """HTML of the puzzle page."""
    return _request("GET", f"/{year}/day/{day}", html=True)


def fetch_input(year: int, day: int) -> str:
    """The personal puzzle input."""
    return _request("GET", f"/{year}/day/{day}/input", html=False)


def post_answer(year: int, day: int, part: int, answer: str) -> str:
    """Submit an answer; returns the HTML of the response page."""
    return _request("POST", f"/{year}/day/{day}/answer", html=True,
                    data={"level": part, "answer": answer})
