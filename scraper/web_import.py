"""Fetch one public resource without following links or loading embedded content."""

from dataclasses import dataclass
from email.message import Message
from ipaddress import IPv6Address, ip_address, ip_network
import socket
from time import monotonic
from urllib.parse import urljoin, urlsplit, urlunsplit

from requests.certs import where as certificate_bundle
from requests.utils import requote_uri
from urllib3 import HTTPConnectionPool, HTTPSConnectionPool, Timeout
from urllib3.exceptions import HTTPError

_MAX_URL = 4096
_MAX_BYTES = 12 * 1024 * 1024
_REDIRECTS = {301, 302, 303, 307, 308}
_HTML_TYPES = {"text/html", "application/xhtml+xml"}
_FILE_TYPES = {
    "application/pdf": ".pdf", "text/plain": ".txt", "text/markdown": ".md", "text/x-markdown": ".md",
    "audio/mpeg": ".mp3", "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/mp4": ".m4a",
    "audio/aac": ".aac", "audio/ogg": ".ogg", "audio/opus": ".opus", "audio/flac": ".flac",
}
_ADDRESS_TRANSLATION = ip_network("64:ff9b::/96"), ip_network("64:ff9b:1::/48")


class FetchError(RuntimeError):
    pass


@dataclass(frozen=True)
class WebPage:
    url: str
    content: bytes
    encoding: str | None
    suffix: str = ".html"


def _public_addresses(host: str, port: int) -> list[str]:
    try:
        results = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise FetchError("Could not resolve the webpage address.") from exc
    addresses = dict.fromkeys(ip_address(result[4][0]) for result in results)
    for address in addresses:
        if not address.is_global or address.is_multicast or address.is_reserved:
            raise ValueError("Use a public webpage address.")
        if isinstance(address, IPv6Address) and (
            address.ipv4_mapped or address.sixtofour or address.teredo
            or any(address in network for network in _ADDRESS_TRANSLATION)
        ):
            raise ValueError("Use a public webpage address.")
    return [str(address) for address in addresses]


def _target(url: str) -> tuple[str, str, str, int, str]:
    if len(url) > _MAX_URL or any(char.isspace() or ord(char) < 32 or char in "\\\x7f" for char in url):
        raise ValueError("Enter a valid HTTP or HTTPS webpage address.")
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").encode("idna").decode("ascii")
        port = parsed.port
        origin = parsed.scheme
        if origin not in {"http", "https"} or not host or port == 0 or "@" in parsed.netloc or "%" in host:
            raise ValueError("Invalid webpage address")
        authority = f"[{host}]" if ":" in host else host
        if port is not None:
            authority = f"{authority}:{port}"
        else:
            port = 443 if origin == "https" else 80
        normalized = requote_uri(urlunsplit((origin, authority, parsed.path or "/", parsed.query, "")))
        target = requote_uri(urlunsplit(("", "", parsed.path or "/", parsed.query, "")))
        return normalized, host, authority, port, target
    except (ValueError, UnicodeError) as exc:
        raise ValueError("Enter a valid HTTP or HTTPS webpage address.") from exc


def _read_source(response, deadline: float, allow_files: bool) -> tuple[bytes, str | None, str]:
    media = Message()
    media["Content-Type"] = response.headers.get("Content-Type", "")
    # Message.get_content_type defaults missing or malformed headers to text/plain.
    content_type = media["Content-Type"].split(";", 1)[0].strip().lower()
    if content_type in _HTML_TYPES:
        suffix = ".html"
    elif allow_files:
        suffix = _FILE_TYPES.get(content_type)
        if not suffix:
            raise ValueError("Use a public link to HTML, PDF, plain text, Markdown, or supported audio.")
    else:
        raise ValueError("This address must return an HTML webpage.")
    if response.headers.get("Content-Encoding", "identity").strip().lower() != "identity":
        raise FetchError("The site did not return an uncompressed response.")
    length = response.headers.get("Content-Length", "")
    if length.isascii() and length.isdigit() and int(length) > _MAX_BYTES:
        raise ValueError("This download exceeds the 12 MiB URL import limit.")
    data = bytearray()
    while part := response.read1(65536, decode_content=False):
        data.extend(part)
        if len(data) > _MAX_BYTES:
            raise ValueError("This download exceeds the 12 MiB URL import limit.")
        if monotonic() >= deadline:
            raise FetchError("The webpage took too long to download.")
    if not data:
        raise ValueError("The website returned an empty response.")
    return bytes(data), media.get_content_charset(), suffix


def fetch_page(url: str, *, allow_files: bool = False) -> WebPage:
    deadline = monotonic() + 30
    accept = "text/html, application/xhtml+xml"
    if allow_files:
        accept += ", " + ", ".join(_FILE_TYPES)
    url = url.strip()
    for _ in range(6):
        url, host, authority, port, target = _target(url)
        for address in _public_addresses(host, port):
            if monotonic() >= deadline:
                raise FetchError("The webpage took too long to download.")
            # Connect to the vetted address. Preserve the original HTTP host and TLS identity.
            pool = (HTTPSConnectionPool(address, port, server_hostname=host, assert_hostname=host,
                                        cert_reqs="CERT_REQUIRED", ca_certs=certificate_bundle())
                    if url.startswith("https://") else HTTPConnectionPool(address, port))
            try:
                with pool, pool.urlopen("GET", target, preload_content=False, redirect=False, retries=False,
                                        timeout=Timeout(connect=4, read=5), headers={
                                            "Host": authority, "Accept": accept,
                                            "Accept-Encoding": "identity", "User-Agent": "ScriptureStudyGraph",
                                        }) as response:
                    if response.status in _REDIRECTS and (location := response.headers.get("Location")):
                        url = urljoin(url, location)
                        break
                    if response.status != 200:
                        raise FetchError(f"The website returned HTTP {response.status}.")
                    content, encoding, suffix = _read_source(response, deadline, allow_files)
                    return WebPage(url, content, encoding, suffix)
            except (OSError, HTTPError):
                continue
        else:
            raise FetchError("Could not download the webpage. Check the address and try again.")
    raise FetchError("The webpage redirected too many times.")
