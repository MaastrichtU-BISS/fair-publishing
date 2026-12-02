import pytest

from fair_publishing import Artefact
from tests.conftest import ALICE, BOB, authorization


def test_the_token_is_write_only_and_kept_per_user(client, secrets, zenodo):
    assert client.get("/api/publishing/token", headers=ALICE).get_json() == {"connected": False}

    saved = client.put("/api/publishing/token", json={"token": " zen-secret "}, headers=ALICE)

    assert saved.status_code == 200
    assert saved.get_json() == {"connected": True}
    assert "zen-secret" not in saved.get_data(as_text=True)
    assert secrets.get("alice", "zenodo_token") == "zen-secret"
    assert client.get("/api/publishing/token", headers=ALICE).get_json() == {"connected": True}
    assert client.get("/api/publishing/token", headers=BOB).get_json() == {"connected": False}
    # It was checked with Zenodo first, with the token itself, trimmed.
    [check] = zenodo.of("GET", "/api/deposit/depositions")
    assert check["url"] == "https://zenodo.test/api/deposit/depositions"
    assert authorization(check) == "Bearer zen-secret"
    assert check["allow_redirects"] is False


def test_an_empty_token_is_refused(client, zenodo):
    resp = client.put("/api/publishing/token", json={"token": "  "}, headers=ALICE)

    assert resp.status_code == 400
    assert resp.get_json()["code"] == "token_missing"
    assert zenodo.calls == []


def test_a_token_zenodo_refuses_is_not_saved(client, secrets, zenodo):
    resp = client.put("/api/publishing/token", json={"token": "123"}, headers=ALICE)

    assert resp.status_code == 400
    body = resp.get_json()
    assert body["code"] == "token_refused"
    assert body["error"].startswith("Zenodo did not accept this token. It may be incomplete or revoked")
    assert "123" not in resp.get_data(as_text=True)
    assert secrets.get("alice", "zenodo_token") is None
    assert client.get("/api/publishing/token", headers=ALICE).get_json() == {"connected": False}


def test_a_refused_token_keeps_the_one_already_saved(client, secrets, zenodo):
    assert client.put("/api/publishing/token", json={"token": "zen-secret"}, headers=ALICE).status_code == 200

    assert client.put("/api/publishing/token", json={"token": "123"}, headers=ALICE).status_code == 400

    assert secrets.get("alice", "zenodo_token") == "zen-secret"


@pytest.mark.parametrize("token", ["abc\u2026def", "\u201czen-secret\u201d", "abc\ndef", "abc def", "zen\x00secret", "x" * 513])
def test_a_malformed_token_is_refused_without_asking_zenodo(client, secrets, zenodo, token):
    resp = client.put("/api/publishing/token", json={"token": token}, headers=ALICE)

    assert resp.status_code == 400
    assert resp.get_json()["code"] == "token_refused"
    assert resp.get_json()["error"].startswith("That is not a Zenodo token")
    assert zenodo.calls == []
    assert secrets.get("alice", "zenodo_token") is None


@pytest.mark.parametrize("status", [401, 403])
def test_a_token_zenodo_answers_401_or_403_to_is_not_saved(client, secrets, zenodo, status):
    zenodo.token_check_status = status

    resp = client.put("/api/publishing/token", json={"token": "zen-secret"}, headers=ALICE)

    assert resp.status_code == 400
    assert resp.get_json()["code"] == "token_refused"
    assert resp.get_json()["error"] == "Zenodo did not accept this token. It may be incomplete or revoked."
    assert secrets.get("alice", "zenodo_token") is None


@pytest.mark.parametrize("trouble", ["down", "error", "redirect", "html", "not_a_list"])
def test_a_token_is_not_saved_when_zenodo_cannot_be_asked(client, secrets, zenodo, monkeypatch, trouble):
    import requests

    import fair_publishing.zenodo as zenodo_module

    if trouble == "down":
        def unreachable(url, **kwargs):
            raise requests.ConnectionError("no route")
        monkeypatch.setattr(zenodo_module.requests, "get", unreachable)
    elif trouble == "error":
        zenodo.fail = True
    elif trouble == "redirect":
        zenodo.token_check_status = 302
    elif trouble == "html":
        # A login or maintenance page in front of Zenodo answering 200.
        zenodo.token_check_body = "<html>Sign in</html>"
    else:
        zenodo.token_check_body = {"hits": []}

    resp = client.put("/api/publishing/token", json={"token": "zen-secret"}, headers=ALICE)

    assert resp.status_code == 503
    assert resp.get_json()["code"] == "repository_unreachable"
    assert secrets.get("alice", "zenodo_token") is None


def test_the_token_can_be_deleted(client, secrets, zenodo):
    client.put("/api/publishing/token", json={"token": "zen-secret"}, headers=ALICE)

    assert client.delete("/api/publishing/token", headers=ALICE).status_code == 204
    assert secrets.get("alice", "zenodo_token") is None


def test_artefacts_are_the_users_own_from_the_host(client, provider):
    provider.add("alice", Artefact("dataset", "d1", "Tenancy clauses", "Labelled clauses", "classification",
                                   legal={"jurisdiction": "NL", "language": "nl"}))
    provider.add("alice", Artefact("model", "m1", "Clause classifier", training_dataset={"id": "d1", "title": "Tenancy clauses"}))
    provider.add("bob", Artefact("dataset", "d9", "Bob's"))

    artefacts = client.get("/api/publishing/artefacts", headers=ALICE).get_json()["artefacts"]

    assert [(a["kind"], a["id"]) for a in artefacts] == [("dataset", "d1"), ("model", "m1")]
    dataset, model = artefacts
    assert dataset["legal"] == {"jurisdiction": "NL", "language": "nl"}
    assert dataset["publication"] is None
    assert model["training_dataset"] == {"id": "d1", "title": "Tenancy clauses", "doi": None}


def test_the_token_check_sends_the_token_even_with_netrc_credentials(tmp_path, monkeypatch):
    """requests replaces a call's Authorization header with ~/.netrc credentials
    unless the call sets auth. check_token goes through real requests here, up
    to the adapter, so the header it would send is the one checked."""
    import requests

    from fair_publishing.zenodo import Zenodo

    netrc = tmp_path / ".netrc"
    netrc.write_text("machine zenodo.test login someone password other\n")
    netrc.chmod(0o600)
    monkeypatch.setenv("NETRC", str(netrc))
    sent = []

    def send(adapter, request, **kwargs):
        sent.append(request)
        response = requests.Response()
        response.status_code = 200
        response._content = b"[]"
        response.request = request
        return response

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)

    Zenodo("https://zenodo.test", "zen-secret").check_token()

    [request] = sent
    assert request.headers["Authorization"] == "Bearer zen-secret"


def test_a_sandbox_refusal_says_sandbox_tokens_are_separate(make_app, zenodo):
    client = make_app(config={"PUBLISHING_ZENODO_URL": "https://sandbox.zenodo.org"}).test_client()

    resp = client.put("/api/publishing/token", json={"token": "123"}, headers=ALICE)

    assert resp.status_code == 400
    assert resp.get_json()["error"].endswith("Zenodo Sandbox only accepts tokens made on sandbox.zenodo.org.")
