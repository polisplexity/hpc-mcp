"""Stdio entry point for the portable job contract."""

import base64
import json
import os
from pathlib import Path
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP

from .client import JOB_ROOT, SSH_ALIAS, describe, prepare, run
from . import environments, recipes
from .slurm import SlurmProfile


server = FastMCP("Polisplexity HPC MCP")
DirectProfile = Literal["local", "ssh"]
Profile = Literal["local", "ssh", "ssh-env", "ssh-r", "slurm"]


def workspace():
    root = os.getenv(JOB_ROOT)
    if not root:
        raise ValueError("Set POLISPLEXITY_HPC_JOB_ROOT to a trusted job workspace")
    return Path(root).resolve(strict=True)


def prepare_from_workspace(manifest: str, profile: str):
    return prepare(workspace(), manifest, profile)


@server.tool()
def hpc_prepare(manifest: str, profile: Profile = "local") -> dict[str, Any]:
    """Check a workspace job against the selected profile and report its identity, requested resources and outputs."""
    return describe(prepare_from_workspace(manifest, profile))


@server.tool()
def hpc_run(manifest: str, profile: DirectProfile = "local") -> dict[str, Any]:
    """Run trusted Python on local or ssh. Check receipt status for succeeded, missing_outputs, failed or timed_out."""
    return run(prepare_from_workspace(manifest, profile), os.getenv(SSH_ALIAS))


@server.tool()
def hpc_list_recipes() -> dict[str, Any]:
    """List operator-installed recipes, parameter bounds and resource requests."""
    return {"recipes": recipes.list_recipes(workspace())}


@server.tool()
def hpc_prepare_recipe(recipe: str, parameters: dict[str, Any]) -> dict[str, Any]:
    """Prepare an approved recipe from bounded parameters and return a manifest for submission."""
    return recipes.prepare_recipe(workspace(), recipe, parameters)


@server.tool()
def hpc_environment_probe() -> dict[str, Any]:
    """Inspect the SSH target and list approved runtimes, including native R and approved Docker images."""
    return environments.probe(workspace() if os.getenv(JOB_ROOT) else None)


@server.tool()
def hpc_environment_prepare(environment: str) -> dict[str, Any]:
    """Prepare or reuse an approved Python wheel lock or R environment on the SSH target."""
    return environments.prepare(workspace(), environment)


@server.tool()
def hpc_environment_run_batch(
    environment: str, manifests: list[str], expected_environment_id: str | None = None,
) -> dict[str, Any]:
    """Run trusted workspace manifests sequentially. For R, supply the environment ID from prepare."""
    return environments.run_batch(workspace(), environment, manifests, expected_environment_id)


@server.tool()
def hpc_verify_artifact(reference: str) -> dict[str, Any]:
    """Rehash a stored SSH artifact by its opaque reference and return its verified metadata."""
    return environments.verify_artifact(reference)


@server.tool()
def hpc_fetch_artifact(reference: str) -> dict[str, Any]:
    """Retrieve a stored SSH artifact and save the verified bytes under the configured client download directory."""
    return environments.fetch_artifact(reference)


@server.tool()
def hpc_ssh_submit(environment: str, manifest: str, request_id: str, expected_environment_id: str) -> dict[str, Any]:
    """Start a detached Docker R job with referenced outputs. Reuse the same UUID and job after a lost response."""
    return environments.ssh_submit(workspace(), environment, manifest, request_id, expected_environment_id)


@server.tool()
def hpc_ssh_status(request_id: str) -> dict[str, Any]:
    """Find a detached SSH job by its request UUID and collect its verified artifact references on completion."""
    return environments.ssh_status(request_id)


@server.tool()
def hpc_slurm_preflight() -> dict[str, Any]:
    """Inspect the authorized Slurm profile and its configured partition."""
    return SlurmProfile.configured().preflight()


@server.tool()
def hpc_slurm_submit(manifest: str, request_id: str) -> dict[str, Any]:
    """Queue a trusted workspace job. Reuse the same UUID to reconcile an interrupted submit."""
    profile = SlurmProfile.configured()
    return profile.submit(prepare_from_workspace(manifest, "slurm"), request_id)


@server.tool()
def hpc_slurm_status(request_id: str) -> dict[str, Any]:
    """Poll the original UUID. A cancelled job can lack a receipt. For unknown, keep the UUID and query again."""
    return SlurmProfile.configured().status(request_id)


@server.tool()
def hpc_slurm_read_json(request_id: str, path: str) -> dict[str, Any]:
    """Read a declared JSON object from a completed Slurm job's verified result receipt."""
    status = SlurmProfile.configured().status(request_id)
    if status["state"] != "succeeded" or not path.endswith(".json"):
        raise ValueError("A successful job and a declared JSON artifact are required")
    receipt = status["receipt"]
    for artifact in receipt["artifacts"]:
        if artifact["path"] == path:
            value = json.loads(base64.b64decode(artifact["base64"], validate=True))
            if not isinstance(value, dict):
                raise ValueError("The JSON artifact must contain an object")
            return {
                "job_id": status["job_id"], "native_id": status["native_id"], "path": path,
                "sha256": artifact["sha256"], "data": value,
            }
    raise ValueError("The JSON artifact is absent from the receipt")


@server.tool()
def hpc_slurm_cancel(request_id: str) -> dict[str, Any]:
    """Request cancellation of a job registered by this profile's submit UUID.

    Poll status until Slurm reports a terminal outcome. An active or unknown
    response does not confirm cancellation. Reusing the UUID preserves the job.
    """
    return SlurmProfile.configured().cancel(request_id)


if __name__ == "__main__":
    server.run()
