"""Abstract base class for platform deployers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional


@dataclass
class DeployResult:
    service_name: str
    platform: str
    url: str
    deploy_id: Optional[str] = None
    status: str = "ok"
    logs: Optional[List[str]] = None


class BasePlatformDeployer(ABC):
    """Each platform deployer implements this interface."""

    def __init__(self, token: str) -> None:
        self.token = token

    @abstractmethod
    def deploy(
        self,
        service_name: str,
        project_name: str,
        source_dir: Path,
        build_command: Optional[str],
        output_dir: Optional[str],
        env_vars: Dict[str, str],
    ) -> DeployResult:
        """Trigger a deploy and return the result."""

    @abstractmethod
    def get_status(self, deploy_id: str) -> Dict:
        """Return current deploy status from the platform."""

    @abstractmethod
    def list_sites(self, project_name: str) -> List[Dict]:
        """List existing sites/projects on the platform."""
