"""CLI — purge/seed demo_users + drivers pair (scripts/docker-smoke, seed_sample_driver)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.demo.defaults import DEMO_CFBD_DRIVER_ID_SMOKE, DEMO_DEFAULT_DRIVER_PASSWORD
from app.demo.pair_sync import purge_demo_pair, seed_demo_pair_http

_REPO_ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_IMAGE = _REPO_ROOT / "tests" / "fixtures" / "images" / "verify_face.jpg"


def _cmd_purge(args: argparse.Namespace) -> int:
    get_settings.cache_clear()
    session = get_session_factory()()
    try:
        result = purge_demo_pair(session, args.id, settings=get_settings())
    except SQLAlchemyError as exc:
        session.rollback()
        print(f"purge failed: {exc}", file=sys.stderr)
        return 1
    finally:
        session.close()
    print(json.dumps(result, indent=2))
    return 0


def _cmd_seed(args: argparse.Namespace) -> int:
    image_path = Path(args.image)
    try:
        result = seed_demo_pair_http(
            base_url=args.base_url,
            driver_id=args.id,
            image_path=image_path,
            password=args.password,
            full_name=args.full_name,
        )
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"seed failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({k: v for k, v in result.items() if k != "access_token"}, indent=2))
    print(f"OK  demo pair {args.id!r} seeded (login password set)")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync demo_users + drivers pair.")
    sub = parser.add_subparsers(dest="command", required=True)

    purge_parser = sub.add_parser("purge", help="Remove user+driver+audit for driver_id")
    purge_parser.add_argument(
        "--id",
        required=True,
        help="driver_id = username (CFBD model, e.g. D0001)",
    )

    seed_parser = sub.add_parser("seed", help="POST /demo/api/signup for driver_id")
    seed_parser.add_argument(
        "--id",
        default=DEMO_CFBD_DRIVER_ID_SMOKE,
        help="driver_id = username (CFBD model, default D0001)",
    )
    seed_parser.add_argument(
        "--password",
        default=DEMO_DEFAULT_DRIVER_PASSWORD,
        help="demo_users password (default: DEMO_DEFAULT_DRIVER_PASSWORD)",
    )
    seed_parser.add_argument("--full-name", default=None, help="drivers.full_name")
    seed_parser.add_argument("--image", default=str(_DEFAULT_IMAGE), help="reference JPEG path")
    seed_parser.add_argument("--base-url", default="http://localhost:8000", help="app base URL")

    args = parser.parse_args()
    if args.command == "purge":
        raise SystemExit(_cmd_purge(args))
    if args.command == "seed":
        raise SystemExit(_cmd_seed(args))
    raise SystemExit(2)


if __name__ == "__main__":
    main()
