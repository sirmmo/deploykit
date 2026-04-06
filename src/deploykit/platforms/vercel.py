"""Vercel deployer — uses the Vercel REST API v13."""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path
from typing import Dict, List, Tuple

import httpx

from deploykit.platforms.base import BasePlatformDeployer, DeployResult

VERCEL_API = "https://api.vercel.com"


class VercelDeployer(BasePlatformDeployer):
    """Deploy to Vercel (static sites and serverless functions)."""

    def __init__(self, token: str) -> None:
        super().__init__(token)
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def deploy(
        self,
        service_name: str,
        project_name: str,
        source_dir: Path,
        build_command: str | None,
        output_dir: str | None,
        env_vars: Dict[str, str],
    ) -> DeployResult:
        project_slug = f"{project_name}-{service_name}"
        project_id = self._get_or_create_project(project_slug, build_command, output_dir)
        self._sync_env_vars(project_id, env_vars)

        if build_command:
            self._run_build(source_dir, build_command, env_vars)

        deploy_dir = source_dir / (output_dir or "dist")
        if not deploy_dir.is_dir():
            raise FileNotFoundError(
                f"Build output directory not found: {deploy_dir}. "
                "Run the build first or check 'output_dir'."
            )

        deploy_id, url = self._push_files(project_id, deploy_dir)
        return DeployResult(
            service_name=service_name,
            platform="vercel",
            url=url,
            deploy_id=deploy_id,
        )

    def get_status(self, deploy_id: str) -> Dict:
        with httpx.Client() as client:
            r = client.get(
                f"{VERCEL_API}/v13/deployments/{deploy_id}",
                headers=self._headers,
            )
            r.raise_for_status()
            return r.json()

    def list_sites(self, project_name: str) -> List[Dict]:
        with httpx.Client() as client:
            r = client.get(f"{VERCEL_API}/v9/projects", headers=self._headers)
            r.raise_for_status()
            prefix = f"{project_name}-"
            return [p for p in r.json().get("projects", []) if p.get("name", "").startswith(prefix)]

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get_or_create_project(
        self,
        name: str,
        build_command: str | None,
        output_dir: str | None,
    ) -> str:
        with httpx.Client() as client:
            r = client.get(f"{VERCEL_API}/v9/projects/{name}", headers=self._headers)
            if r.status_code == 200:
                return r.json()["id"]

            body: Dict = {"name": name, "framework": None}
            if build_command:
                body["buildCommand"] = build_command
            if output_dir:
                body["outputDirectory"] = output_dir

            r = client.post(f"{VERCEL_API}/v9/projects", headers=self._headers, json=body)
            r.raise_for_status()
            return r.json()["id"]

    def _sync_env_vars(self, project_id: str, env_vars: Dict[str, str]) -> None:
        if not env_vars:
            return
        with httpx.Client() as client:
            r = client.get(
                f"{VERCEL_API}/v9/projects/{project_id}/env",
                headers=self._headers,
            )
            r.raise_for_status()
            existing = {e["key"]: e["id"] for e in r.json().get("envs", [])}

            for key, value in env_vars.items():
                payload = {
                    "key": key,
                    "value": value,
                    "type": "plain",
                    "target": ["production", "preview", "development"],
                }
                if key in existing:
                    client.patch(
                        f"{VERCEL_API}/v9/projects/{project_id}/env/{existing[key]}",
                        headers=self._headers,
                        json=payload,
                    )
                else:
                    client.post(
                        f"{VERCEL_API}/v9/projects/{project_id}/env",
                        headers=self._headers,
                        json=payload,
                    )

    def _run_build(self, source_dir: Path, command: str, env_vars: Dict[str, str]) -> None:
        env = {**os.environ, **env_vars}
        result = subprocess.run(command, shell=True, cwd=source_dir, env=env)
        if result.returncode != 0:
            raise RuntimeError(f"Build command failed with exit code {result.returncode}")

    def _push_files(self, project_id: str, deploy_dir: Path) -> Tuple[str, str]:
        """Upload files via Vercel file upload API and create a deployment."""
        file_shas: List[Dict] = []

        with httpx.Client(timeout=120) as client:
            for file_path in sorted(deploy_dir.rglob("*")):
                if not file_path.is_file():
                    continue
                body = file_path.read_bytes()
                rel = file_path.relative_to(deploy_dir).as_posix()
                sha = hashlib.sha1(body).hexdigest()

                client.post(
                    f"{VERCEL_API}/v2/files",
                    headers={
                        "Authorization": f"Bearer {self.token}",
                        "Content-Type": "application/octet-stream",
                        "x-vercel-digest": sha,
                        "x-now-digest": sha,
                    },
                    content=body,
                )
                file_shas.append({"file": rel, "sha": sha, "size": len(body)})

            r = client.post(
                f"{VERCEL_API}/v13/deployments",
                headers=self._headers,
                json={
                    "name": project_id,
                    "files": file_shas,
                    "projectSettings": {"outputDirectory": None},
                    "target": "production",
                },
            )
            r.raise_for_status()
            deploy = r.json()
            url = deploy.get("url", "")
            if url and not url.startswith("http"):
                url = f"https://{url}"
            return deploy["id"], url
