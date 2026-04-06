"""Load and validate deployment.json, resolve secret and cross-service references."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, Field, model_validator


class BuildConfig(BaseModel):
    command: Optional[str] = None
    output_dir: Optional[str] = None
    dockerfile: Optional[str] = None
    env: Dict[str, str] = Field(default_factory=dict)


class ServiceConfig(BaseModel):
    name: str
    type: str  # static | web | worker | function
    platform: str  # netlify | vercel | railway | render | fly
    source: Optional[str] = None
    build: BuildConfig = Field(default_factory=BuildConfig)
    env_vars: Dict[str, str] = Field(default_factory=dict)
    domain: Optional[str] = None

    # Resolved at runtime after all services are deployed
    url: Optional[str] = None


class SecretsConfig(BaseModel):
    source: str = "env"  # env | dotenv | vault
    dotenv_file: str = ".env.secrets"
    keys: List[str] = Field(default_factory=list)


class DeploymentConfig(BaseModel):
    project: str
    services: List[ServiceConfig]
    secrets: SecretsConfig = Field(default_factory=SecretsConfig)

    @model_validator(mode="after")
    def _unique_service_names(self) -> "DeploymentConfig":
        names = [s.name for s in self.services]
        if len(names) != len(set(names)):
            raise ValueError("Service names must be unique")
        return self


def _load_dotenv(path: Path) -> Dict[str, str]:
    result: Dict[str, str] = {}
    if not path.exists():
        return result
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            k, _, v = line.partition("=")
            result[k.strip()] = v.strip().strip('"').strip("'")
    return result


def _resolve_ref(value: str, secrets: Dict[str, str], services: List[ServiceConfig]) -> str:
    """Expand ${secrets.KEY} and ${services.NAME.url} references in a string."""
    def replace(m: re.Match) -> str:
        expr = m.group(1)
        parts = expr.split(".")
        if parts[0] == "secrets" and len(parts) == 2:
            return secrets.get(parts[1], m.group(0))
        if parts[0] == "services" and len(parts) == 3 and parts[2] == "url":
            svc = next((s for s in services if s.name == parts[1]), None)
            return svc.url or m.group(0) if svc else m.group(0)
        return m.group(0)
    return re.sub(r"\$\{([^}]+)\}", replace, value)


def load_config(path: Path) -> Tuple[DeploymentConfig, Dict[str, str]]:
    """
    Load a deployment.json file. Returns (config, secrets_dict).
    Secrets are resolved from env or dotenv but NOT yet substituted into env_vars
    (that happens per-platform at deploy time, so URLs can be filled first).
    """
    raw = json.loads(path.read_text())
    cfg = DeploymentConfig.model_validate(raw)

    secrets: Dict[str, str] = {}
    if cfg.secrets.source == "env":
        for key in cfg.secrets.keys:
            val = os.environ.get(key)
            if val:
                secrets[key] = val
    elif cfg.secrets.source == "dotenv":
        dotenv_path = path.parent / cfg.secrets.dotenv_file
        env_file = _load_dotenv(dotenv_path)
        for key in cfg.secrets.keys:
            if key in env_file:
                secrets[key] = env_file[key]

    return cfg, secrets


def resolve_env_vars(
    env_vars: Dict[str, str],
    secrets: Dict[str, str],
    services: List[ServiceConfig],
) -> Dict[str, str]:
    """Substitute all references in an env_vars dict."""
    return {k: _resolve_ref(v, secrets, services) for k, v in env_vars.items()}
