"""DeployKit CLI — deploy your stack from a deployment.json."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import List, Optional

import typer
from rich.console import Console
from rich.table import Table

from deploykit import __version__
from deploykit.config import DeploymentConfig, ServiceConfig, load_config, resolve_env_vars
from deploykit.platforms import DEPLOYERS

app = typer.Typer(
    name="deploykit",
    help="General-purpose cloud deployment CLI.",
    no_args_is_help=True,
)
console = Console()


def _find_config(path: Optional[Path]) -> Path:
    if path:
        return path.resolve()
    for candidate in [Path("deployment.json"), Path("deploy.json")]:
        if candidate.exists():
            return candidate.resolve()
    typer.echo("No deployment.json found. Pass --config or run from the project root.", err=True)
    raise typer.Exit(1)


def _token_for(platform: str) -> str:
    env_map = {
        "netlify": "NETLIFY_AUTH_TOKEN",
        "vercel": "VERCEL_TOKEN",
        "railway": "RAILWAY_TOKEN",
        "render": "RENDER_API_KEY",
        "fly": "FLY_API_TOKEN",
    }
    env_key = env_map.get(platform, f"{platform.upper()}_TOKEN")
    token = os.environ.get(env_key)
    if not token:
        typer.echo(f"Missing {env_key} environment variable for platform '{platform}'.", err=True)
        raise typer.Exit(1)
    return token


# ---------------------------------------------------------------------------
# deploy
# ---------------------------------------------------------------------------

@app.command()
def deploy(
    config: Optional[Path] = typer.Option(None, "--config", "-c", help="Path to deployment.json"),
    service: Optional[List[str]] = typer.Option(None, "--service", "-s", help="Deploy only this service (repeatable)"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Validate config and show plan without deploying"),
    skip_build: bool = typer.Option(False, "--skip-build", help="Skip build step, use existing output dir"),
) -> None:
    """Deploy all services (or specific ones) defined in deployment.json."""
    cfg_path = _find_config(config)
    cfg, secrets = load_config(cfg_path)
    base_dir = cfg_path.parent

    targets = cfg.services
    if service:
        targets = [s for s in cfg.services if s.name in service]
        missing = set(service) - {s.name for s in targets}
        if missing:
            typer.echo(f"Unknown service(s): {', '.join(missing)}", err=True)
            raise typer.Exit(1)

    console.rule(f"[bold]DeployKit[/bold] v{__version__} — {cfg.project}")

    if dry_run:
        _show_plan(cfg, targets, secrets, base_dir)
        return

    results = []
    for svc in targets:
        platform = svc.platform
        if platform not in DEPLOYERS:
            console.print(f"[yellow]⚠[/yellow]  Platform '{platform}' not yet supported — skipping {svc.name}")
            continue

        token = _token_for(platform)
        deployer = DEPLOYERS[platform](token)

        source_dir = (base_dir / svc.source).resolve() if svc.source else base_dir
        env_vars = resolve_env_vars(svc.env_vars, secrets, cfg.services)

        console.print(f"\n[bold cyan]→ Deploying[/bold cyan] [bold]{svc.name}[/bold] to [bold]{platform}[/bold]")

        try:
            result = deployer.deploy(
                service_name=svc.name,
                project_name=cfg.project,
                source_dir=source_dir,
                build_command=None if skip_build else svc.build.command,
                output_dir=svc.build.output_dir,
                env_vars=env_vars,
            )
            svc.url = result.url
            results.append(result)
            console.print(f"  [green]✓[/green] {svc.name} → {result.url}")
        except Exception as exc:
            console.print(f"  [red]✗[/red] {svc.name} failed: {exc}")
            raise typer.Exit(1) from exc

    if results:
        console.print()
        table = Table(show_header=True, header_style="bold")
        table.add_column("Service")
        table.add_column("Platform")
        table.add_column("URL")
        table.add_column("Deploy ID")
        for r in results:
            table.add_row(r.service_name, r.platform, r.url, r.deploy_id or "—")
        console.print(table)


# ---------------------------------------------------------------------------
# status
# ---------------------------------------------------------------------------

@app.command()
def status(
    deploy_id: str = typer.Argument(..., help="Deploy ID returned by 'deploy'"),
    platform: str = typer.Option(..., "--platform", "-p", help="Platform name (netlify, vercel, ...)"),
) -> None:
    """Check the status of a specific deployment."""
    if platform not in DEPLOYERS:
        typer.echo(f"Platform '{platform}' not supported.", err=True)
        raise typer.Exit(1)
    token = _token_for(platform)
    deployer = DEPLOYERS[platform](token)
    result = deployer.get_status(deploy_id)
    console.print_json(json.dumps(result))


# ---------------------------------------------------------------------------
# list
# ---------------------------------------------------------------------------

@app.command(name="list")
def list_sites(
    config: Optional[Path] = typer.Option(None, "--config", "-c"),
) -> None:
    """List existing deployments for this project on all platforms."""
    cfg_path = _find_config(config)
    cfg, _ = load_config(cfg_path)

    platforms_used = {s.platform for s in cfg.services if s.platform in DEPLOYERS}
    for platform in sorted(platforms_used):
        token = _token_for(platform)
        deployer = DEPLOYERS[platform](token)
        sites = deployer.list_sites(cfg.project)
        console.print(f"\n[bold]{platform}[/bold] ({len(sites)} site(s)):")
        for s in sites:
            console.print(f"  • {s.get('name', '?')}  →  {s.get('url', s.get('ssl_url', ''))}")


# ---------------------------------------------------------------------------
# validate
# ---------------------------------------------------------------------------

@app.command()
def validate(
    config: Optional[Path] = typer.Option(None, "--config", "-c"),
) -> None:
    """Parse and validate deployment.json without deploying."""
    cfg_path = _find_config(config)
    cfg, secrets = load_config(cfg_path)
    console.print(f"[green]✓[/green] {cfg_path} is valid")
    _show_plan(cfg, cfg.services, secrets, cfg_path.parent)


# ---------------------------------------------------------------------------
# init
# ---------------------------------------------------------------------------

@app.command()
def init(
    output: Path = typer.Option(Path("deployment.json"), "--output", "-o"),
) -> None:
    """Generate a starter deployment.json in the current directory."""
    if output.exists():
        typer.echo(f"{output} already exists. Remove it first to re-initialise.", err=True)
        raise typer.Exit(1)

    template = {
        "$schema": "https://raw.githubusercontent.com/yourorg/deploykit/main/deployment.schema.json",
        "project": Path.cwd().name,
        "services": [
            {
                "name": "frontend",
                "type": "static",
                "platform": "netlify",
                "source": "./frontend",
                "build": {"command": "npm run build", "output_dir": "dist"},
                "env_vars": {},
            }
        ],
        "secrets": {"source": "env", "keys": []},
    }
    output.write_text(json.dumps(template, indent=2) + "\n")
    console.print(f"[green]✓[/green] Created {output}")


# ---------------------------------------------------------------------------
# version
# ---------------------------------------------------------------------------

@app.command()
def version() -> None:
    """Print the deploykit version."""
    typer.echo(__version__)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _show_plan(
    cfg: DeploymentConfig,
    targets: List[ServiceConfig],
    secrets: dict,
    base_dir: Path,
) -> None:
    console.print(f"\n[bold]Project:[/bold] {cfg.project}")
    for svc in targets:
        source_dir = (base_dir / svc.source).resolve() if svc.source else base_dir
        env_vars = resolve_env_vars(svc.env_vars, secrets, cfg.services)
        console.print(f"\n  [bold]{svc.name}[/bold]")
        console.print(f"    platform : {svc.platform}")
        console.print(f"    type     : {svc.type}")
        console.print(f"    source   : {source_dir}")
        if svc.build.command:
            console.print(f"    build    : {svc.build.command}")
        if svc.build.output_dir:
            console.print(f"    output   : {svc.build.output_dir}")
        console.print(f"    env_vars : {', '.join(env_vars.keys()) if env_vars else '(none)'}")

        unresolved = [k for k in cfg.secrets.keys if k not in secrets]
        if unresolved:
            console.print(f"    [yellow]⚠ unresolved secrets: {', '.join(unresolved)}[/yellow]")


def main() -> None:
    app()
