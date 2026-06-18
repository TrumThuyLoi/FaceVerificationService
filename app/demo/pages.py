"""Load and render static HTML from web/demo/ (PLAN 11.2)."""

from __future__ import annotations

from html import escape
from pathlib import Path

WEB_DEMO_DIR = Path(__file__).resolve().parents[2] / "web" / "demo"


def _read_page(filename: str) -> str:
    return (WEB_DEMO_DIR / filename).read_text(encoding="utf-8")


def _flash_html(message: str | None, *, variant: str = "error") -> str:
    if not message:
        return ""
    return (
        f'<div class="flash flash-{variant}" role="alert">'
        f"{escape(message)}</div>"
    )


def register_page(*, error: str | None = None, username: str = "") -> str:
    html = _read_page("register.html")
    return (
        html.replace("<!--FLASH-->", _flash_html(error))
        .replace("<!--USERNAME-->", escape(username))
    )


def login_page(*, error: str | None = None, username: str = "") -> str:
    html = _read_page("login.html")
    return (
        html.replace("<!--FLASH-->", _flash_html(error))
        .replace("<!--USERNAME-->", escape(username))
    )


def demo_home_page() -> str:
    return _read_page("index.html")
