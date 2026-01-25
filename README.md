# sentinel

PR Review Gate (FastAPI). Profiles, invariants, and policy are scoped per repository.

This service enforces profile-validated pull request reviews. PR reviews are **blocked** if no compatible repository profile exists.
All authoritative state (profiles, invariants, reviews, comments) is stored in the database.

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

## Local Development (Docker Compose)

```bash
docker compose -f docker-compose-dev.yaml up --build
```

The compose file publishes randomized host ports:
- API: run `docker compose -f docker-compose-dev.yaml port api 8000` to see the mapped host port
- DB: run `docker compose -f docker-compose-dev.yaml port db 5432` to see the mapped host port

View logs:
```bash
docker compose -f docker-compose-dev.yaml logs -f
```

For private repos via SSH, mount your SSH key and set `GIT_SSH_KEY_PATH` or `GIT_SSH_COMMAND` in your `.env`.

## Environment Variables
- `DATABASE_URL` (default: `sqlite:///./data/app.db`; docker-compose-dev uses Postgres)
- `PROFILE_STALENESS_DAYS` (default: `30`)
- `PROFILING_MODE` (`stub` or `filesystem`)
- `REPO_ROOT` (required for `filesystem` mode; repository working copies are stored here)
- `PROFILE_WORKER_POLL_SECONDS` (default: `5`)
- `GITHUB_TOKEN` (required to publish Check Runs and PR comments)
- `GITHUB_API_BASE` (default: `https://api.github.com`)
- `GOOGLE_AI_WORKSPACE_API_KEY` (optional; enables LLM invariant draft proposals)
- `GOOGLE_AI_WORKSPACE_ENDPOINT` (default: `https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`)
- `GOOGLE_AI_MODEL_ID` (default: `gemini-2.5-pro`)
- `GOOGLE_AI_THINKING_BUDGET` (optional; integer thinking budget)
- `GIT_REMOTE_URL_TEMPLATE` (optional fallback if you do not onboard repositories; e.g. `git@github.com:{repo}.git`)
- `GIT_SSH_KEY_PATH` (optional; path to SSH private key for git operations)
- `GIT_SSH_COMMAND` (optional; overrides SSH command, e.g. `ssh -i /keys/id_rsa -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new`)
- `PROFILE_REPOS` (comma-separated repo IDs to auto-enqueue on worker start)
- `PROFILE_BASE_SHA_MODE` (`head` or `sha`)
- `PROFILE_BASE_SHA` (default: `HEAD`)

## API Usage & Flow
### 1) Onboard a repository (stores remote URL and enqueues profiling)
```bash
curl -X POST "http://localhost:8000/profiles/repositories/org/repo/onboard" \
  -H "Content-Type: application/json" \
  -d '{
    "remote_url":"https://github.com/org/repo.git",
    "base_sha":"abc123"
  }'
```

### 2) Profiling worker
The worker clones/fetches the repository into `REPO_ROOT` (when `PROFILING_MODE=filesystem`), generates a profile, and stores profile facts in the database. If the LLM is enabled, it proposes invariant drafts for review.
Ensure both the API and worker use the same `DATABASE_URL` so queued jobs are visible to the worker.

### 3) Review/approve invariant drafts
Policies and invariants are stored in the database. LLM-proposed invariants are created as drafts and require explicit approval before enforcement.

List invariant drafts:
```bash
curl "http://localhost:8000/policies/repositories/org/repo/drafts"
```

Approve a draft (activates it as the current invariant set):
```bash
curl -X POST "http://localhost:8000/policies/repositories/org/repo/drafts/1/approve" \
  -H "Content-Type: application/json" \
  -d '{"draft_id":1}'
```

### 4) Request a PR review
```bash
curl -X POST "http://localhost:8000/reviews/pull-requests" \
  -H "Content-Type: application/json" \
  -d '{
    "event_type":"pull_request",
    "repo_id":"org/repo",
    "pr_number":42,
    "head_sha":"def456",
    "base_sha":"abc123",
    "changed_files":["services/billing/app.py"],
    "diff_text":"diff --git a/services/billing/app.py b/services/billing/app.py",
    "github_check":{
      "repo_full_name":"org/repo",
      "head_sha":"def456",
      "check_name":"sentinel/pr-review"
    }
  }'
```

If no profile exists for `base_sha`, the response is a deterministic failure and should be used to block merges.

## Profiling (manual enqueue)
Create a profile job without onboarding (useful when repositories are already present under `REPO_ROOT` or you use `GIT_REMOTE_URL_TEMPLATE`):

```bash
curl -X POST "http://localhost:8000/profiles/repositories/org/repo/generate" \
  -H "Content-Type: application/json" \
  -d '{"base_sha":"abc123"}'
```

## Worker Bootstrapping
If `PROFILE_REPOS` is set, the worker enqueues those repos on startup using `PROFILE_BASE_SHA_MODE`. If not set, the worker enqueues any repositories previously onboarded via the API.

Retrieve latest profile:

```bash
curl "http://localhost:8000/profiles/repositories/org/repo/latest"
```

## GitHub Checks
If `github_check` is provided, the service attempts to publish a Check Run. Failures in publishing are treated as blocking (fail closed). LLM reasoning is posted as a PR comment when enabled; comment failures do not unblock merges.

## Notes
- Push events are ignored by design. Only `pull_request` review requests are supported.
- `filesystem` profiling mode expects repos at `REPO_ROOT/<repo_id>` or `REPO_ROOT/<repo_id_with_underscores>`; the worker can clone/fetch when repositories are onboarded.
- Profile compatibility is currently enforced by exact `base_sha` match. Extend `ProfileValidationService` if you want merge-base range validation.
