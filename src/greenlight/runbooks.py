"""The only place commands are defined. The model picks a key; it never writes a command."""

import subprocess

from greenlight.config import settings

# Placeholders: replace with real, idempotent commands. A retried job runs again.
RUNBOOKS: dict[str, list[str]] = {
    "payment_gateway_restart": ["echo", "restart payment-gateway-worker"],
    "redis_worker_restart": ["echo", "restart redis-worker"],
    "clear_stuck_queue": ["echo", "clear stuck queue"],
}


def _result(exit_code: int, mode: str, stdout: str = "", stderr: str = "") -> dict:
    return {"success": exit_code == 0, "exit_code": exit_code, "stdout": stdout, "stderr": stderr, "mode": mode}


def execute(key: str) -> dict:
    """Run an allowlisted runbook, or report a dry run."""
    mode = settings.remediation_mode
    if key not in RUNBOOKS:
        return _result(127, mode, stderr="Unknown remediation key")
    if mode == "dry-run":
        return _result(0, mode, stdout=f"DRY-RUN: {key}")
    try:
        process = subprocess.run(
            RUNBOOKS[key],
            capture_output=True,
            text=True,
            timeout=settings.remediation_timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return _result(-1, mode, stderr="Execution timed out")
    except OSError as exc:
        return _result(126, mode, stderr=f"Runbook could not be started: {exc.strerror or exc}")
    return _result(process.returncode, mode, process.stdout.strip(), process.stderr.strip())
