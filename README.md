# deploykit

A CLI tool to deploy multi-service projects to cloud platforms from a single `deployment.json` config.

## Installation

```bash
pip install deploykit
```

Or with [uv](https://github.com/astral-sh/uv) for development:

```bash
uv pip install -e ".[dev]"
```

## Quick start

**1. Generate a starter config:**

```bash
dk init
```

**2. Set your platform token(s):**

```bash
export NETLIFY_AUTH_TOKEN=your_token_here
export VERCEL_TOKEN=your_token_here
```

**3. Deploy:**

```bash
dk deploy
```

## Commands

| Command | Description |
|---|---|
| `dk deploy` | Deploy all services defined in `deployment.json` |
| `dk deploy --dry-run` | Validate config and show the deployment plan without deploying |
| `dk deploy --service frontend` | Deploy only the named service (repeatable) |
| `dk deploy --skip-build` | Skip the build step, use existing output directory |
| `dk validate` | Parse and validate `deployment.json` without deploying |
| `dk status <deploy-id> --platform netlify` | Check the status of a specific deployment |
| `dk list` | List existing deployments for this project on all platforms |
| `dk init` | Generate a starter `deployment.json` in the current directory |
| `dk version` | Print the deploykit version |

All commands accept `--config / -c <path>` to point at a non-default config file.

## deployment.json

The config file describes your project and its services. By default deploykit looks for `deployment.json` or `deploy.json` in the current directory.

```json
{
  "$schema": "./deployment.schema.json",
  "project": "my-app",
  "services": [
    {
      "name": "frontend",
      "type": "static",
      "platform": "netlify",
      "source": "./frontend",
      "build": {
        "command": "npm run build",
        "output_dir": "dist"
      },
      "env_vars": {
        "VITE_API_URL": "${services.backend.url}"
      }
    },
    {
      "name": "backend",
      "type": "web",
      "platform": "vercel",
      "source": "./backend",
      "env_vars": {
        "DATABASE_URL": "${secrets.DATABASE_URL}",
        "SECRET_KEY": "${secrets.SECRET_KEY}"
      }
    }
  ],
  "secrets": {
    "source": "env",
    "keys": ["DATABASE_URL", "SECRET_KEY"]
  }
}
```

### Service fields

| Field | Required | Description |
|---|---|---|
| `name` | yes | Unique identifier for the service |
| `type` | yes | `static`, `web`, `worker`, or `function` |
| `platform` | yes | Target platform (see [Supported platforms](#supported-platforms)) |
| `source` | no | Path to the service directory (relative to config file) |
| `build.command` | no | Build command to run before deploying |
| `build.output_dir` | no | Directory to deploy after the build |
| `build.dockerfile` | no | Path to a Dockerfile (for container-based platforms) |
| `env_vars` | no | Environment variables to set on the deployed service |
| `domain` | no | Custom domain to attach to the deployment |

### Secrets

Secrets can be loaded from environment variables (default) or a `.env` file:

```json
"secrets": {
  "source": "env",
  "keys": ["DATABASE_URL", "API_KEY"]
}
```

```json
"secrets": {
  "source": "dotenv",
  "dotenv_file": ".env.secrets",
  "keys": ["DATABASE_URL", "API_KEY"]
}
```

### Variable interpolation

`env_vars` values support two reference forms:

- `${secrets.KEY}` — injects a secret loaded from env or dotenv
- `${services.NAME.url}` — injects the URL of another service (resolved after that service deploys)

Cross-service URL references are resolved in deploy order, so list dependencies before the services that reference them.

## Supported platforms

| Platform | `platform` value | Token env var |
|---|---|---|
| Netlify | `netlify` | `NETLIFY_AUTH_TOKEN` |
| Vercel | `vercel` | `VERCEL_TOKEN` |
| Railway | `railway` | `RAILWAY_TOKEN` |
| Render | `render` | `RENDER_API_KEY` |
| Fly.io | `fly` | `FLY_API_TOKEN` |

Copy `.env.example` to `.env` and fill in the tokens for the platforms you use.

## Adding a new platform

1. Create `src/deploykit/platforms/<name>.py` subclassing `BasePlatformDeployer`:

```python
from deploykit.platforms.base import BasePlatformDeployer, DeployResult

class MyPlatformDeployer(BasePlatformDeployer):
    def deploy(self, service_name, project_name, source_dir, build_command, output_dir, env_vars):
        ...
        return DeployResult(service_name=service_name, platform="myplatform", url="https://...")

    def get_status(self, deploy_id):
        ...

    def list_sites(self, project_name):
        ...
```

2. Register it in `src/deploykit/platforms/__init__.py`:

```python
from deploykit.platforms.myplatform import MyPlatformDeployer

DEPLOYERS = {
    ...,
    "myplatform": MyPlatformDeployer,
}
```

3. Add its token env var to the `_token_for()` map in `src/deploykit/cli.py`.

## Development

```bash
# Install dev dependencies
uv pip install -e ".[dev]"

# Run tests
pytest

# Lint / format
ruff check src tests
black src tests
```

## License

MIT
