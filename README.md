# PR status agent

Ask it about open pull requests and it writes the Slack status post:
**Open PRs: status update (date, time IST)**, grouped into Merged, In a train,
Approved and waiting, and Needs attention, one line per PR.

It reads GitHub only. It never posts, merges or comments.

## Tools

| Tool | What it reads |
|---|---|
| `list_open_prs` | Open PRs in the repo, for one author or everyone |
| `get_pr_status` | One PR: merged/open, draft, conflicts, auto-merge, latest review per reviewer, check counts and failing checks |
| `list_merge_trains` | Recent batch-train PRs and which PRs each one carries |
| `get_pr_comments` | A PR's latest comments, where bots explain holds and drops |

All calls go to `GITHUB_BASE_URL`, so a simulator can answer them instead of real GitHub.

## Run it

```powershell
cd "$HOME\Desktop\pr-status-agent"
.venv\Scripts\python -m pip install -r requirements.txt
$env:ANTHROPIC_API_KEY = "<your key>"
$env:GITHUB_TOKEN = (gh auth token)
.venv\Scripts\python agent.py "status of my open PRs (velalagan-pixel)"
```

As a service (OpenAI-compatible chat endpoint):

```powershell
.venv\Scripts\python -m uvicorn server:app --port 8080
```

Then `POST http://localhost:8080/v1/chat/completions` with `{"messages": [{"role": "user", "content": "status of #7523 and #7981"}]}`.

## Tracing (Future AGI)

Calls are traced with the traceAI auto tracer: no tracing code in the agent. Traces land in the
Future AGI project `pr-status-agent`. Keys come from Future AGI → Keys and are never committed.

```powershell
$env:FI_API_KEY = "<key>"; $env:FI_SECRET_KEY = "<secret>"; $env:FI_PROJECT_NAME = "pr-status-agent"
.venv\Scripts\fi-instrument .venv\Scripts\python.exe agent.py "status of my open PRs (velalagan-pixel)"
.venv\Scripts\fi-instrument .venv\Scripts\python.exe -m uvicorn server:app --port 8080
```

Give the venv's Python by path: a bare `python` after `fi-instrument` can pick a different Python
that doesn't have the agent's packages. `fi-instrument doctor` shows what is traced.

## Settings

| Variable | Default |
|---|---|
| `ANTHROPIC_API_KEY` | required (or `ant auth login`) |
| `GITHUB_TOKEN` | optional, but unauthenticated GitHub allows only 60 calls an hour and can't see private repos |
| `GITHUB_REPO` | `future-agi/future-agi` |
| `GITHUB_BASE_URL` | `https://api.github.com` |
| `TRAIN_BOT` | `app/futureagi-devflow-train` |
| `AGENT_MODEL` | `claude-opus-5-5` |

## Things to test it on

- A merged PR, a PR in a train, an approved PR in no train, a draft, a PR with conflicts
- A PR number that doesn't exist (it should say so, not drop it)
- GitHub failing or rate-limited (it should say which PRs it couldn't check)
- Asking for "everyone's PRs" (many PRs: does it stay within its step limit?)
