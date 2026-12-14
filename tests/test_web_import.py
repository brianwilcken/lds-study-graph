from unittest.mock import MagicMock, Mock

import pytest

from scraper import web_import


def _dns(address):
    return [(None, None, None, "", (address, 0))]


def test_fetch_pins_public_address_and_preserves_https_hostname(monkeypatch):
    monkeypatch.setattr(web_import.socket, "getaddrinfo", Mock(return_value=_dns("93.184.216.34")))
    connection = MagicMock()
    response = connection.urlopen.return_value.__enter__.return_value
    response.status = 200
    response.headers = {"Content-Type": "text/html; charset=utf-8"}
    response.read1.side_effect = [b"<p>Study text</p>", b""]
    pool = Mock(return_value=connection)
    monkeypatch.setattr(web_import, "HTTPSConnectionPool", pool)

    page = web_import.fetch_page("https://example.org/chapter?lang=en#section")

    assert page == web_import.WebPage("https://example.org/chapter?lang=en", b"<p>Study text</p>", "utf-8")
    assert pool.call_args.args == ("93.184.216.34", 443)
    assert pool.call_args.kwargs["server_hostname"] == pool.call_args.kwargs["assert_hostname"] == "example.org"
    assert connection.urlopen.call_args.args == ("GET", "/chapter?lang=en")
    assert connection.urlopen.call_args.kwargs["headers"]["Host"] == "example.org"
    assert connection.urlopen.call_args.kwargs["redirect"] is False


def test_fetch_rechecks_every_redirect_before_connecting(monkeypatch):
    lookup = Mock(side_effect=[_dns("93.184.216.34"), _dns("192.168.68.70")])
    monkeypatch.setattr(web_import.socket, "getaddrinfo", lookup)
    connection = MagicMock()
    response = connection.urlopen.return_value.__enter__.return_value
    response.status = 302
    response.headers = {"Location": "http://internal.example.org:11434/"}
    pool = Mock(return_value=connection)
    internal_pool = Mock()
    monkeypatch.setattr(web_import, "HTTPSConnectionPool", pool)
    monkeypatch.setattr(web_import, "HTTPConnectionPool", internal_pool)

    with pytest.raises(ValueError, match="public webpage"):
        web_import.fetch_page("https://example.org/chapter")

    pool.assert_called_once()
    internal_pool.assert_not_called()
    assert lookup.call_count == 2


@pytest.mark.parametrize(("mime", "suffix"), [
    ("text/plain; charset=utf-8", ".txt"), ("text/markdown", ".md"), ("application/pdf", ".pdf"),
    ("audio/mpeg", ".mp3"), ("image/png", None), ("", None),
])
def test_direct_file_links_are_opt_in_and_bounded(monkeypatch, mime, suffix):
    monkeypatch.setattr(web_import.socket, "getaddrinfo", Mock(return_value=_dns("93.184.216.34")))
    connection = MagicMock()
    response = connection.urlopen.return_value.__enter__.return_value
    response.status = 200
    response.headers = {"Content-Type": mime}
    response.read1.side_effect = [b"Content", b""]
    monkeypatch.setattr(web_import, "HTTPSConnectionPool", Mock(return_value=connection))
    url = "https://example.org/download"
    with pytest.raises(ValueError, match="HTML webpage"):
        web_import.fetch_page(url)
    if suffix:
        assert web_import.fetch_page(url, allow_files=True).suffix == suffix
        response.headers["Content-Length"] = str(web_import._MAX_BYTES + 1)
        with pytest.raises(ValueError, match="12 MiB"):
            web_import.fetch_page(url, allow_files=True)
    else:
        with pytest.raises(ValueError, match="public link"):
            web_import.fetch_page(url, allow_files=True)
