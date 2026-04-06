"""Tests for deployment.json loading and reference resolution."""

import json
import os
import tempfile
from pathlib import Path

import pytest

from deploykit.config import load_config, resolve_env_vars, DeploymentConfig


MINIMAL = {
    "project": "test-app",
    "services": [
        {
            "name": "frontend",
            "type": "static",
            "platform": "netlify",
            "source": "./frontend",
            "build": {"command": "npm run build", "output_dir": "dist"},
            "env_vars": {"VITE_API": "${services.backend.url}"},
        },
        {
            "name": "backend",
            "type": "web",
            "platform": "vercel",
            "source": "./backend",
        },
    ],
    "secrets": {"source": "env", "keys": ["MY_SECRET"]},
}


def write_config(tmp_path: Path, data: dict) -> Path:
    p = tmp_path / "deployment.json"
    p.write_text(json.dumps(data))
    return p


def test_load_minimal(tmp_path):
    cfg_path = write_config(tmp_path, MINIMAL)
    cfg, secrets = load_config(cfg_path)
    assert cfg.project == "test-app"
    assert len(cfg.services) == 2
    assert cfg.services[0].name == "frontend"


def test_secrets_from_env(tmp_path, monkeypatch):
    monkeypatch.setenv("MY_SECRET", "supersecret")
    cfg_path = write_config(tmp_path, MINIMAL)
    _, secrets = load_config(cfg_path)
    assert secrets.get("MY_SECRET") == "supersecret"


def test_secrets_missing_from_env(tmp_path):
    cfg_path = write_config(tmp_path, MINIMAL)
    _, secrets = load_config(cfg_path)
    assert "MY_SECRET" not in secrets


def test_resolve_env_vars_cross_service(tmp_path):
    cfg_path = write_config(tmp_path, MINIMAL)
    cfg, secrets = load_config(cfg_path)
    # Simulate backend URL being set after deploy
    cfg.services[1].url = "https://my-backend.vercel.app"
    env = resolve_env_vars(cfg.services[0].env_vars, secrets, cfg.services)
    assert env["VITE_API"] == "https://my-backend.vercel.app"


def test_resolve_env_vars_secret(tmp_path):
    cfg_path = write_config(tmp_path, MINIMAL)
    cfg, _ = load_config(cfg_path)
    secrets = {"MY_SECRET": "abc123"}
    svc = cfg.services[0]
    svc.env_vars["MY_KEY"] = "${secrets.MY_SECRET}"
    env = resolve_env_vars(svc.env_vars, secrets, cfg.services)
    assert env["MY_KEY"] == "abc123"


def test_duplicate_service_names_raises(tmp_path):
    data = {**MINIMAL, "services": [
        {"name": "dup", "type": "static", "platform": "netlify"},
        {"name": "dup", "type": "static", "platform": "netlify"},
    ]}
    cfg_path = write_config(tmp_path, data)
    with pytest.raises(Exception):
        load_config(cfg_path)


def test_secrets_from_dotenv(tmp_path):
    dotenv = tmp_path / ".env.secrets"
    dotenv.write_text('DB_URL="postgresql://localhost/test"\n')
    data = {
        "project": "x",
        "services": [{"name": "s", "type": "web", "platform": "vercel"}],
        "secrets": {"source": "dotenv", "dotenv_file": ".env.secrets", "keys": ["DB_URL"]},
    }
    cfg_path = write_config(tmp_path, data)
    _, secrets = load_config(cfg_path)
    assert secrets["DB_URL"] == "postgresql://localhost/test"
