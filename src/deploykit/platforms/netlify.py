"""Netlify deployer — uses the Netlify API v1."""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path
from typing import Dict, List, Tuple

import httpx

from deploykit.platforms.base import BasePlatformDeployer, DeployResult

NETLIFY_API = "https://api.netlify.com/api/v1"


class NetlifyDeployer(BasePlatformDeployer):
    """Deploy static sites to Netlify."""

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
        site_name = f"{project_name}-{service_name}"
        site_id = self._get_or_create_site(site_name, env_vars)

        if build_command:
            self._run_build(source_dir, build_command, env_vars)

        deploy_dir = source_dir / (output_dir or "dist")
        if not deploy_dir.is_dir():
            raise FileNotFoundError(
                f"Build output directory not found: {deploy_dir}. "
                "Run the build first or check 'output_dir'."
            )

        deploy_id, url = self._push_files(site_id, deploy_dir)
        return DeployResult(
            service_name=service_name,
            platform="netlify",
            url=url,
            deploy_id=deploy_id,
        )

    def get_status(self, deploy_id: str) -> Dict:
        with httpx.Client() as client:
            r = client.get(f"{NETLIFY_API}/deploys/{deploy_id}", headers=self._headers)
            r.raise_for_status()
            return r.json()

    def list_sites(self, project_name: str) -> List[Dict]:
        with httpx.Client() as client:
            r = client.get(f"{NETLIFY_API}/sites", headers=self._headers)
            r.raise_for_status()
            prefix = f"{project_name}-"
            return [s for s in r.json() if s.get("name", "").startswith(prefix)]

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get_or_create_site(self, site_name: str, env_vars: Dict[str, str]) -> str:
        with httpx.Client() as client:
            r = client.get(
                f"{NETLIFY_API}/sites",
                headers=self._headers,
                params={"filter": "all"},
            )
            r.raise_for_status()
            for site in r.json():
                if site.get("name") == site_name:
                    site_id = site["id"]
                    self._set_env_vars(client, site_id, env_vars)
                    return site_id

            body: Dict = {"name": site_name}
            r = client.post(f"{NETLIFY_API}/sites", headers=self._headers, json=body)
            r.raise_for_status()
            site_id = r.json()["id"]
            self._set_env_vars(client, site_id, env_vars)
            return site_id

    def _set_env_vars(self, client: httpx.Client, site_id: str, env_vars: Dict[str, str]) -> None:
        if not env_vars:
            return
        payload = [
            {"key": k, "values": [{"value": v, "context": "all"}]}
            for k, v in env_vars.items()
        ]
        client.patch(
            f"{NETLIFY_API}/accounts/sites/{site_id}/env",
            headers=self._headers,
            json=payload,
        )

    def _run_build(self, source_dir: Path, command: str, env_vars: Dict[str, str]) -> None:
        env = {**os.environ, **env_vars}
        result = subprocess.run(command, shell=True, cwd=source_dir, env=env)
        if result.returncode != 0:
            raise RuntimeError(f"Build command failed with exit code {result.returncode}")

    def _push_files(self, site_id: str, deploy_dir: Path) -> Tuple[str, str]:
        """Create a file-digest deploy and upload only changed files."""
        files: Dict[str, str] = {}
        file_bodies: Dict[str, bytes] = {}

        for file_path in deploy_dir.rglob("*"):
            if not file_path.is_file():
                continue
            rel = "/" + file_path.relative_to(deploy_dir).as_posix()
            body = file_path.read_bytes()
            sha = hashlib.sha1(body).hexdigest()
            files[rel] = sha
            file_bodies[rel] = body

        with httpx.Client(timeout=120) as client:
            r = client.post(
                f"{NETLIFY_API}/sites/{site_id}/deploys",
                headers=self._headers,
                json={"files": files, "async": False},
            )
            r.raise_for_status()
            deploy = r.json()
            deploy_id = deploy["id"]
            required = deploy.get("required", [])

            for sha in required:
                for rel_path, file_sha in files.items():
                    if file_sha == sha:
                        body = file_bodies[rel_path]
                        upload_headers = {
                            "Authorization": f"Bearer {self.token}",
                            "Content-Type": "application/octet-stream",
                        }
                        ru = client.put(
                            f"{NETLIFY_API}/deploys/{deploy_id}/files{rel_path}",
                            headers=upload_headers,
                            content=body,
                        )
                        ru.raise_for_status()
                        break

            url = deploy.get("ssl_url") or deploy.get("url") or ""
            return deploy_id, url
