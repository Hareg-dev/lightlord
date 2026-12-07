"""
FastAPI application entry point.

Registers the webhook router and global middleware.
"""
from __future__ import annotations

import logging

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from litelord.api.webhook import router as webhook_router
from litelord.config import get_settings

settings = get_settings()

# Configure structured logging
structlog.configure(
    wrapper_class=structlog.make_filtering_bound_logger(
        logging.getLevelName(settings.log_level)
    ),
)

app = FastAPI(
    title="LiteLord",
    description="Autonomous PR Reviewer & Test Generator",
    version="0.1.0",
    docs_url="/docs" if not settings.is_production else None,
    redoc_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[],   # no browser clients — this is a server-to-server webhook
    allow_methods=["POST"],
    allow_headers=["*"],
)

app.include_router(webhook_router)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "version": "0.1.0"}
