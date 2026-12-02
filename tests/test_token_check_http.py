"""Zenodo.check_token over a real local socket: what it sends, and how long
it can be held."""
import threading
import time

import pytest

import fair_publishing.zenodo as zenodo_module
from fair_publishing.zenodo import RepositoryError, TokenRefused, Zenodo
from tests.test_zenodo_records import Server, _bounded

LISTING = "/api/deposit/depositions?size=1"


@pytest.fixture
def server():
    running = Server()
    yield running
    running.close()


def test_the_token_is_sent_as_a_bearer_even_with_netrc_credentials(server, tmp_path, monkeypatch):
    """requests replaces a call's Authorization header with ~/.netrc
    credentials unless the call sets auth; the check sets it."""
    netrc = tmp_path / ".netrc"
    netrc.write_text("machine 127.0.0.1 login someone password other\n")
    netrc.chmod(0o600)
    monkeypatch.setenv("NETRC", str(netrc))
    server.routes[LISTING] = (200, {"Content-Type": "application/json"}, b"[]")

    Zenodo(server.base, "zen-secret").check_token()

    [request] = server.requests
    assert request["headers"]["Authorization"] == "Bearer zen-secret"
    assert request["headers"]["Accept-Encoding"] == "identity"


def test_a_trickled_answer_stops_at_the_deadline(server, monkeypatch):
    monkeypatch.setattr(zenodo_module, "TOKEN_CHECK_TIMEOUT_SECONDS", 0.5)
    release = threading.Event()

    def trickle(handler):
        handler.send_response(200)
        handler.send_header("Connection", "close")
        handler.end_headers()
        try:
            handler.wfile.write(b"[")
            while not release.is_set():
                handler.wfile.write(b" ")
                handler.wfile.flush()
                time.sleep(0.05)
        except OSError:
            pass

    server.routes[LISTING] = trickle

    outcome = _bounded(lambda: Zenodo(server.base, "zen-secret").check_token(), release)

    assert isinstance(outcome.get("error"), RepositoryError) and "took too long" in str(outcome["error"])


def test_a_refusal_is_read_from_the_status_without_waiting_for_its_body(server):
    release = threading.Event()

    def stalled(handler):
        handler.send_response(403)
        handler.send_header("Content-Length", "1000")
        handler.end_headers()
        handler.wfile.flush()
        release.wait(5)

    server.routes[LISTING] = stalled

    started = time.monotonic()
    outcome = _bounded(lambda: Zenodo(server.base, "123").check_token(), release)

    assert isinstance(outcome.get("error"), TokenRefused)
    assert time.monotonic() - started < 2


def test_an_answer_larger_than_a_listing_is_not_read(server, monkeypatch):
    monkeypatch.setattr(zenodo_module, "TOKEN_CHECK_MAX_BYTES", 10)
    server.routes[LISTING] = (200, {"Content-Type": "application/json"}, b"[" + b" " * 20 + b"]")

    with pytest.raises(RepositoryError):
        Zenodo(server.base, "zen-secret").check_token()
