# GreenLight

GreenLight helps handle server problems. When a monitoring tool such as Alertmanager reports one, for example a database refusing connections, an LLM reads the error log and suggests a fix from a fixed list. The suggestion arrives on Telegram, where you can approve or dismiss it. Nothing runs without your approval.

## How it works

```mermaid
flowchart LR
    S[Alertmanager] --> A[API]
    A <-->|redacted log| L[LLM]
    A <-->|approve or dismiss| T[Telegram]
    A --> D[(PostgreSQL)]
    D <--> W[Worker]
```

- The LLM can only pick from the commands in [`runbooks.py`](src/greenlight/runbooks.py). It can't write its own.
- Passwords and keys are masked before the log is sent to the LLM.
- Each approval works once, expires after 5 minutes and only counts from listed users.
- The API never runs commands. A separate worker does.

Built with Python, FastAPI, PostgreSQL and Docker.

## Run it

With Docker installed:

```bash
cp .env.example .env
docker compose up --build
```

To get suggestions and Telegram approvals, follow the [setup guide](docs/setup.md).

## Tests

```bash
pip install -e ".[dev]"
ruff check .
pytest
```

## Limitations

- The included commands only print a message. Replace them with real ones.
- Masking can miss unusual secrets, and the database keeps the original log.
- If the API stops while the LLM is working, that alert gets no suggestion.

[MIT License](LICENSE)
