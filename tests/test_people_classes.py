import pytest

from app.people.classes import SECRETS, classify


@pytest.mark.parametrize(
    ("method", "path", "want"),
    [
        ("PUT", "/v1/auto-deploy", SECRETS),
        ("POST", "/v1/auto-deploy/request", SECRETS),
        ("DELETE", "/v1/auto-deploy/request", SECRETS),
        ("POST", "/v1/auto-deploy/request/claim", None),
        ("POST", "/v1/auto-deploy/available", None),
        ("POST", "/v1/auto-deploy/progress", None),
        ("POST", "/v1/auto-deploy/report", None),
        ("GET", "/v1/auto-deploy", None),
    ],
)
def test_updater_reports_are_not_guarded(method, path, want):
    assert classify(method, path) == want
