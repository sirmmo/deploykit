# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Install in dev mode (use uv, which manages the .venv)
uv pip install -e ".[dev]"

# Run all tests
pytest

# Run a single test
pytest tests/test_config.py::test_load_minimal

# Lint
ruff check src tests

# Format
black src tests

# Run the CLI directly
dk deploy --dry-run
dk validate
```

## Architecture

**deploykit** is a CLI tool that reads a `deployment.json` config and deploys multi-service projects to cloud platforms.

### Core flow

1. `cli.py` — Typer app with commands: `deploy`, `status`, `list`, `validate`, `init`, `version`. Reads config, resolves tokens from env vars, instantiates the right deployer, calls it.
2. `config.py` — Pydantic models (`DeploymentConfig`, `ServiceConfig`, `BuildConfig`, `SecretsConfig`) + `load_config()` + `resolve_env_vars()`. Secrets can come from env vars or a dotenv file. `env_vars` values support `${secrets.KEY}` and `${services.NAME.url}` interpolation; cross-service URL refs are resolved only at deploy time (after earlier services set their `.url`).
3. `platforms/` — `BasePlatformDeployer` ABC defines `deploy()`, `get_status()`, `list_sites()`. Concrete implementations: `NetlifyDeployer`, `VercelDeployer`. `DEPLOYERS` dict in `platforms/__init__.py` is the registry — add new platforms there.

### Adding a new platform

1. Create `src/deploykit/platforms/<name>.py` subclassing `BasePlatformDeployer`.
2. Register it in `platforms/__init__.py` under `DEPLOYERS`.
3. Add its token env var to the `_token_for()` map in `cli.py`.

### deployment.json schema

Key fields: `project` (string), `services` (list), `secrets` (source + keys). Service names must be unique. The `deployment.schema.json` in the repo root is the authoritative JSON Schema.

Line length is 100 (black + ruff).
