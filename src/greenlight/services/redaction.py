"""Strip credentials and personal data from incident text before it reaches the LLM.

Pattern matching reduces exposure; it cannot guarantee that nothing gets through.
"""

import re

_SECRET_WORDS = r"(?:api[_-]?key|secret|token|password|passwd|pwd|private[_-]?key|credential)"
# A name containing a secret word, e.g. DB_PASSWORD or AWS_SECRET_ACCESS_KEY.
_SECRET_NAME = rf"(?<![A-Za-z0-9])(?:[A-Za-z0-9]+[_-])*{_SECRET_WORDS}(?:[_-][A-Za-z0-9]+)*"
_PEM_MARKER = r"-----{} [A-Z0-9 ]*(?:PRIVATE KEY|CERTIFICATE)[A-Z0-9 ]*-----"

# Order matters: multi-line and specific patterns run before generic ones.
_RULES: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(_PEM_MARKER.format("BEGIN") + ".*?" + _PEM_MARKER.format("END"), re.I | re.S),
        "[REDACTED_KEY_MATERIAL]",
    ),
    (
        re.compile(
            r"^(\s*(?:authorization|proxy-authorization|x-api-key|x-auth-token|x-access-token|cookie|set-cookie)"
            r"\s*:\s*)[^\n]+$",
            re.I | re.M,
        ),
        r"\1[REDACTED]",
    ),
    (re.compile(r"(\bBearer\s+)[A-Za-z0-9._~+\-/]+=*", re.I), r"\1[REDACTED]"),
    (re.compile(r"(\bBasic\s+)[A-Za-z0-9+/=]{8,}", re.I), r"\1[REDACTED]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"), "[REDACTED_JWT]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"), "[REDACTED_SLACK_TOKEN]"),
    # user:password@ in any URL scheme (postgresql://, redis://, amqp://, https://...)
    (
        re.compile(r"\b([a-z][a-z0-9+.-]*://)[^:/\s@]*:[^/\s]+@", re.I),
        r"\1[REDACTED_USER]:[REDACTED_PASSWORD]@",
    ),
    (re.compile(rf"([?&]{_SECRET_NAME}=)[^&#\s]+", re.I), r"\1[REDACTED]"),
    # name=value, name: value, "name": "value". Quoted values may contain spaces.
    (
        re.compile(
            rf"""({_SECRET_NAME}["']?\s*[:=]\s*)(?:"(?:\\.|[^"\\\n])*"|'[^'\n]*'|[^\s,;"'`&}}]+)""",
            re.I,
        ),
        r"\1[REDACTED]",
    ),
    (re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I), "[REDACTED_EMAIL]"),
]


def redact_text(text: str) -> str:
    for pattern, replacement in _RULES:
        text = pattern.sub(replacement, text)
    return text
