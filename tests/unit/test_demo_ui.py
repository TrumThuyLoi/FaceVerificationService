"""Demo face UI static assets (PLAN 12.4)."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_demo_home_loads_html_without_bearer(demo_enabled_client: TestClient) -> None:
    response = demo_enabled_client.get("/demo")
    assert response.status_code == 200
    assert 'id="form-register"' in response.text
    assert 'id="user-dashboard"' in response.text
    assert 'id="admin-dashboard"' in response.text
    assert 'id="brand-actions"' in response.text
    assert 'data-demo-camera' in response.text
    assert 'data-input-id="reg-image"' in response.text
    assert 'data-input-id="ver-image"' in response.text
    assert "/demo/static/camera.js" in response.text
    assert "session-bar" not in response.text
    assert 'class="nav nav-authenticated"' not in response.text
    assert "Demo face" not in response.text


def test_register_and_login_pages_hide_demo_face_nav(
    demo_enabled_client: TestClient,
) -> None:
    register = demo_enabled_client.get("/demo/register")
    assert register.status_code == 200
    assert 'class="nav nav-public"' in register.text
    assert "Đăng ký" in register.text
    assert "Đăng nhập" in register.text
    assert 'href="/demo"' not in register.text

    login = demo_enabled_client.get("/demo/login")
    assert login.status_code == 200
    assert 'class="nav nav-public"' in login.text
    assert 'href="/demo"' not in login.text


def test_demo_static_stylesheet_light_green_theme(demo_enabled_client: TestClient) -> None:
    response = demo_enabled_client.get("/demo/static/styles.css")
    assert response.status_code == 200
    text = response.text
    assert ".brand-actions" in text
    assert "--accent: #00a651" in text
    assert "--surface: #ffffff" in text


def test_demo_static_common_js(demo_enabled_client: TestClient) -> None:
    response = demo_enabled_client.get("/demo/static/demo-common.js")
    assert response.status_code == 200
    text = response.text
    assert "demoRenderBrandSession" in text
    assert "btn-logout" in text


def test_demo_static_app_js_has_jwt_client_auth(demo_enabled_client: TestClient) -> None:
    response = demo_enabled_client.get("/demo/static/app.js")
    assert response.status_code == 200
    text = response.text
    assert "brand-actions" in text
    assert "demoRenderBrandSession" in text
    assert "Authorization" in text
    assert "initDashboard" in text
    assert "demoInitCameraPickers" in text
    assert "demoCameraStopAll" in text


def test_demo_static_camera_js(demo_enabled_client: TestClient) -> None:
    response = demo_enabled_client.get("/demo/static/camera.js")
    assert response.status_code == 200
    text = response.text
    assert "getUserMedia" in text
    assert "demoInitCameraPickers" in text
    assert "demoCameraStopAll" in text
    assert "DataTransfer" in text


def test_demo_static_dashboard_js(demo_enabled_client: TestClient) -> None:
    response = demo_enabled_client.get("/demo/static/dashboard.js")
    assert response.status_code == 200
    text = response.text
    assert "verify-history" in text
    assert "admin/drivers" in text
    assert "admin/users" in text
    assert "btn-delete-user" in text
    assert "initDashboard" in text


def test_demo_static_login_js_stores_token(demo_enabled_client: TestClient) -> None:
    response = demo_enabled_client.get("/demo/static/login.js")
    assert response.status_code == 200
    assert "access_token" in response.text


def test_login_page_includes_scripts(demo_enabled_client: TestClient) -> None:
    response = demo_enabled_client.get("/demo/login")
    assert response.status_code == 200
    assert "/demo/static/demo-common.js" in response.text
    assert "/demo/static/login.js" in response.text


def test_register_page_includes_register_js(demo_enabled_client: TestClient) -> None:
    response = demo_enabled_client.get("/demo/register")
    assert response.status_code == 200
    assert "/demo/static/register.js" in response.text
    assert "/demo/static/camera.js" in response.text
    assert 'data-demo-camera' in response.text
