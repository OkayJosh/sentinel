# PR Review Gate (FastAPI)

This service enforces profile-validated pull request reviews. PR reviews are **blocked** if no compatible repository profile exists.

## Key Rules
- Profiling is asynchronous only.
- Reviews require a published profile for the PR base SHA.
- LLMs are not used for blocking decisions.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run API

```bash
uvicorn app.main:app --reload
```

## Run Profiling Worker

```bash
python -m app.worker
```

## Environment Variables
- `DATABASE_URL` (default: `sqlite:///./data/app.db`)
- `ARTIFACT_ROOT` (default: `./data/profiles`)
- `PROFILE_STALENESS_DAYS` (default: `30`)
- `PROFILING_MODE` (`stub` or `filesystem`)
- `REPO_ROOT` (required for `filesystem` mode)
- `PROFILE_WORKER_POLL_SECONDS` (default: `5`)
- `INVARIANTS_PATH` (default: `./app/policies/invariants.yaml`)

## Profiling
Create a profile job:

```bash
curl -X POST "http://localhost:8000/profiles/repositories/org/repo/generate" \
  -H "Content-Type: application/json" \
  -d '{"base_sha":"abc123"}'
```

Retrieve latest profile:

```bash
curl "http://localhost:8000/profiles/repositories/org/repo/latest"
```

## Review

```bash
curl -X POST "http://localhost:8000/reviews/pull-requests" \
  -H "Content-Type: application/json" \
  -d '{
    "repo_id":"org/repo",
    "pr_number":42,
    "head_sha":"def456",
    "base_sha":"abc123",
    "changed_files":["services/billing/app.py"]
  }'
```

If no profile exists for `base_sha`, the response is a deterministic failure and should be used to block merges.

## Notes
- Push events are ignored by design. Only `pull_request` review requests are supported.
- `filesystem` profiling mode expects repos at `REPO_ROOT/<repo_id>` or `REPO_ROOT/<repo_id_with_underscores>`.
- Profile compatibility is currently enforced by exact `base_sha` match. Extend `ProfileValidationService` if you want merge-base range validation.
