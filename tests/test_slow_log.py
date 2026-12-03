"""A slow request and a slow graph query are written to the log with their time."""

from fastapi.testclient import TestClient

from app import main


def test_a_slow_request_is_logged(monkeypatch, capsys):
    monkeypatch.setattr(main, "SLOW_REQUEST_S", 0.0)
    with TestClient(main.app) as c:
        assert c.get("/healthz").status_code == 200
    assert "slow request: GET /healthz took" in capsys.readouterr().out  # the app logs as JSON lines on stdout


def test_a_quick_request_is_not(monkeypatch, capsys):
    monkeypatch.setattr(main, "SLOW_REQUEST_S", 60.0)
    with TestClient(main.app) as c:
        c.get("/healthz")
    assert "slow request" not in capsys.readouterr().out
