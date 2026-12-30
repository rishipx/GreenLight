"""Turn an Alertmanager payload into ``CrashReport`` objects."""

import json
import logging
from typing import Any

from pydantic import ValidationError

from greenlight.schemas import HOST_RE, CrashReport, Severity

logger = logging.getLogger(__name__)

_SEVERITIES = {"P0": Severity.P0, "P1": Severity.P1, "P2": Severity.P2, "CRITICAL": Severity.P0}


def _mapping(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _to_report(alert: dict) -> CrashReport:
    labels = _mapping(alert.get("labels"))
    annotations = _mapping(alert.get("annotations"))

    host = str(labels.get("instance") or "unknown").split(":", 1)[0]
    lines = [
        f"Alert: {labels.get('alertname', 'unknown')}",
        f"Summary: {annotations.get('summary', '')}",
        f"Description: {annotations.get('description', '')}",
        f"Labels: {json.dumps(labels, sort_keys=True)}",
    ]
    return CrashReport(
        service_name=str(labels.get("service") or labels.get("job") or "alertmanager")[:64],
        host_ip=host if HOST_RE.fullmatch(host) else "unknown",
        severity=_SEVERITIES.get(str(labels.get("severity", "")).upper(), Severity.P1),
        error_trace="\n".join(lines)[:50_000],
    )


def alertmanager_reports(payload: dict) -> list[CrashReport]:
    """Firing alerts only. A malformed alert is skipped, not allowed to sink the batch."""
    alerts = payload.get("alerts")
    reports = []
    for alert in alerts if isinstance(alerts, list) else []:
        if not isinstance(alert, dict) or alert.get("status", "firing") != "firing":
            continue
        try:
            reports.append(_to_report(alert))
        except ValidationError:
            logger.warning("Skipped an invalid alert")
    return reports
