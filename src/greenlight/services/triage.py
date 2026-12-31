"""LLM diagnosis. Any failure still yields a diagnosis, just one with nothing to approve."""

import logging

from openai import OpenAI

from greenlight.config import settings
from greenlight.runbooks import RUNBOOKS
from greenlight.schemas import CrashReport, Severity, TriageDiagnosis
from greenlight.services.redaction import redact_text

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You triage production incidents from log excerpts. Return only JSON with root_cause, "
    "severity (P0/P1/P2), suggested_fix, remediation_key, confidence_score (0 to 1). "
    f"The remediation_key MUST be one of: {', '.join(sorted(RUNBOOKS))}. "
    "If none clearly applies, return null for remediation_key. Never emit shell syntax. "
    "suggested_fix is descriptive only."
)


def no_recommendation(reason: str, severity: Severity) -> TriageDiagnosis:
    return TriageDiagnosis(
        root_cause=f"No automated diagnosis available: {reason}",
        severity=severity,
        suggested_fix="Manual investigation required.",
        remediation_key=None,
        confidence_score=0.0,
    )


def enforce_allowlist(diagnosis: TriageDiagnosis) -> TriageDiagnosis:
    if diagnosis.remediation_key is None or diagnosis.remediation_key in RUNBOOKS:
        return diagnosis
    logger.warning("Model proposed an unknown runbook: %s", diagnosis.remediation_key[:64])
    return diagnosis.model_copy(
        update={
            "remediation_key": None,
            "confidence_score": 0.0,
            "suggested_fix": "Model proposed an unapproved remediation. Manual investigation required.",
        }
    )


def analyze(report: CrashReport) -> TriageDiagnosis:
    if not settings.llm_api_key:
        return no_recommendation("LLM triage is not configured", report.severity)

    prompt = (
        f"Service: {report.service_name}\nHost: {report.host_ip}\n"
        f"Source severity: {report.severity.value}\nLog:\n{redact_text(report.error_trace)}"
    )
    try:
        # A timeout, so a slow provider cannot hold a server thread for long.
        with OpenAI(api_key=settings.llm_api_key, base_url=settings.llm_base_url, timeout=20, max_retries=1) as client:
            response = client.chat.completions.create(
                model=settings.llm_model,
                messages=[{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}],
                response_format={"type": "json_object"},
                temperature=0,
            )
        diagnosis = TriageDiagnosis.model_validate_json(response.choices[0].message.content or "{}")
    except Exception:
        logger.exception("Triage failed")
        return no_recommendation("LLM triage failed or returned invalid output", report.severity)
    return enforce_allowlist(diagnosis)
