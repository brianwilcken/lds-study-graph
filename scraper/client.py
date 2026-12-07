"""HTTP client with polite rate limiting for churchofjesuschrist.org."""

import time

import requests

BASE_URL = "https://www.churchofjesuschrist.org"


class ConferenceClient:
    """A small wrapper around requests that adds a delay between requests
    so we don't hammer the Church's servers."""

    def __init__(self, delay: float = 1.0, timeout: float = 30.0):
        self.delay = delay
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": (
                    "lds-conference-scraper/0.1 (personal research tool; "
                    "contact: local)"
                )
            }
        )
        self._last_request = 0.0

    def _throttle(self):
        elapsed = time.monotonic() - self._last_request
        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)
        self._last_request = time.monotonic()

    def get(self, url: str) -> str:
        """Fetch a URL and return the response text, honoring the delay."""
        self._throttle()
        resp = self.session.get(url, timeout=self.timeout)
        resp.raise_for_status()
        resp.encoding = "utf-8"
        return resp.text