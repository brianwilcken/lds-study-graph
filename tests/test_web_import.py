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
