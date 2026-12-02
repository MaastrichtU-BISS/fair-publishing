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
    """requests would replace a call's Authorization header with ~/.netrc
    credentials; the check does not go through requests."""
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

    started = time.monotonic()
    outcome = _bounded(lambda: Zenodo(server.base, "zen-secret").check_token(), release)

    assert isinstance(outcome.get("error"), RepositoryError) and "took too long" in str(outcome["error"])
    assert time.monotonic() - started < 1.5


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


def test_a_body_that_stalls_after_one_byte_stops_near_the_deadline(server, monkeypatch):
    monkeypatch.setattr(zenodo_module, "TOKEN_CHECK_TIMEOUT_SECONDS", 0.5)
    release = threading.Event()

    def stall(handler):
        handler.send_response(200)
        handler.send_header("Content-Length", "100")
        handler.end_headers()
        handler.wfile.write(b"[")
        handler.wfile.flush()
        release.wait(5)

    server.routes[LISTING] = stall

    started = time.monotonic()
    outcome = _bounded(lambda: Zenodo(server.base, "zen-secret").check_token(), release)

    assert isinstance(outcome.get("error"), RepositoryError)
    assert time.monotonic() - started < 1.5


@pytest.mark.parametrize("location", ["https://elsewhere.test/login", "http://[::1", None])
def test_a_redirect_is_not_followed_or_read(server, monkeypatch, location):
    """Zenodo never redirects the listing; whatever does is not Zenodo answering.
    The redirect's body (here one that never ends) is not read, and a broken
    Location is not parsed."""
    monkeypatch.setattr(zenodo_module, "TOKEN_CHECK_TIMEOUT_SECONDS", 0.5)
    release = threading.Event()

    def redirect(handler):
        handler.send_response(302)
        if location is not None:
            handler.send_header("Location", location)
        handler.send_header("Content-Length", "1000")
        handler.end_headers()
        handler.wfile.flush()
        release.wait(5)

    server.routes[LISTING] = redirect

    started = time.monotonic()
    outcome = _bounded(lambda: Zenodo(server.base, "zen-secret").check_token(), release)

    assert isinstance(outcome.get("error"), RepositoryError) and not isinstance(outcome["error"], TokenRefused)
    assert str(outcome["error"]) == "Zenodo answered 302"
    assert time.monotonic() - started < 1
    assert server.paths() == [LISTING]


def test_a_redirect_through_the_route_is_a_503(server, make_app):
    server.routes[LISTING] = (302, {"Location": "http://[::1"}, b"")
    client = make_app(config={"PUBLISHING_ZENODO_URL": server.base}).test_client()

    resp = client.put("/api/publishing/token", json={"token": "zen-secret"}, headers={"X-User": "alice"})

    assert resp.status_code == 503
    assert resp.get_json()["code"] == "repository_unreachable"
