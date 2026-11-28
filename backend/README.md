# Backend

FastAPI service for secure-role-gated-docs. Full documentation (API contract, rules, demo)
is in the [repository README](../README.md).

```bash
pip install -e ".[dev]"
uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
pytest && ruff check . && ruff format --check .
```
