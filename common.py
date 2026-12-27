"""Shared helpers for the keys-mcp server (paths, bridge HTTP, JSON output)."""

from __future__ import annotations

import json
import os
from pathlib import Path

from bitwig_core_mcp import paths as _paths
from bitwig_core_mcp.bridge import BridgeError, bridge_request as _core_bridge_request
from bitwig_core_mcp.core import project_info

BRIDGE_BASE = (
    os.environ.get("KEYS_MCP_BASE_URL")
    or os.environ.get("DRUMSMCP_BASE_URL")
    or os.environ.get("BITWIG_MCP_BASE_URL")
    or "http://127.0.0.1:8182"
).rstrip("/")

_RESOLVER = _paths.PathResolver(
    base_url=BRIDGE_BASE,
    work_env_keys=(
        "KEYS_MCP_WORK_DIR",
        "KEYS_MCP_DSP_WORK_DIR",
        "DRUMSMCP_WORK_DIR",
        "DRUMSMCP_DSP_WORK_DIR",
    ),
    samples_env_keys=(
        "KEYS_MCP_SAMPLES_DIR",
        "BITWIG_MANAGED_SAMPLES_DIR",
        "DRUMSMCP_SAMPLES_DIR",
    ),
)

WORK_DIR = _RESOLVER.work_dir()


def project_snapshot() -> dict | None:
    try:
        return project_info(base_url=BRIDGE_BASE)
    except Exception:
        return None


def bridge_request(
    method: str,
    path: str,
    query: dict | None = None,
    body: dict | None = None,
    timeout: float = 30.0,
):
    return _core_bridge_request(
        method,
        path,
        query=query,
        body=body,
        timeout=timeout,
        base_url=BRIDGE_BASE,
    )


def project_bpm(default: float = 120.0) -> float:
    try:
        session = bridge_request("GET", "/v1/session", timeout=5)
        tempo = (session.get("transport") or {}).get("tempo")
        if tempo is not None:
            value = float(tempo)
            if value > 0:
                return value
    except Exception:
        pass
    return float(default)


def json_default(value):
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f"not JSON serializable: {type(value)!r}")


__all__ = [
    "BRIDGE_BASE",
    "BridgeError",
    "WORK_DIR",
    "bridge_request",
    "json_default",
    "project_bpm",
    "project_snapshot",
]
