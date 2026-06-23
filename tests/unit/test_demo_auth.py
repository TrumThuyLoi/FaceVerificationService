"""Demo auth routes — no DB (PLAN 11.1)."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_demo_routes_hidden_when_disabled(demo_disabled_client: TestClient) -> None:
    assert demo_disabled_client.get("/demo/register").status_code == 404
    assert demo_disabled_client.get("/demo/login").status_code == 404
    assert demo_disabled_client.get("/demo").status_code == 404
    assert demo_disabled_client.get("/demo/static/styles.css").status_code == 404


def test_register_form_get(demo_enabled_client: TestClient) -> None:
    response = demo_enabled_client.get("/demo/register")
    assert response.status_code == 200
    assert "Đăng ký tài xế" in response.text
    assert 'id="form-signup"' in response.text


def test_login_form_get(demo_enabled_client: TestClient) -> None:
    response = demo_enabled_client.get("/demo/login")
    assert response.status_code == 200
    assert "Đăng nhập" in response.text
    assert "/demo/static/styles.css" in response.text
