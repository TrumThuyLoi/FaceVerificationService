"""Aggregate API routers."""

from fastapi import APIRouter

from app.api import health, register, verify

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(verify.router)
api_router.include_router(register.router)
