"""Platform deployer registry."""
from __future__ import annotations

from deploykit.platforms.netlify import NetlifyDeployer
from deploykit.platforms.vercel import VercelDeployer

DEPLOYERS = {
    "netlify": NetlifyDeployer,
    "vercel": VercelDeployer,
}

__all__ = ["DEPLOYERS", "NetlifyDeployer", "VercelDeployer"]
