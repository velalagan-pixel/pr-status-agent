"""GitHub tools the agent can call.

Every call goes to GITHUB_BASE_URL (default https://api.github.com), so a test
harness can point the agent at a simulated GitHub instead of the real one.
"""

import os
import re
from collections import Counter

import httpx

API = os.environ.get("GITHUB_BASE_URL", "https://api.github.com").rstrip("/")
REPO = os.environ.get("GITHUB_REPO", "future-agi/future-agi")
TRAIN_BOT = os.environ.get("TRAIN_BOT", "app/futureagi-devflow-train")


def _client() -> httpx.Client:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return httpx.Client(base_url=API, headers=headers, timeout=30)


def _pr_link(number: int) -> str:
    return f"https://github.com/{REPO}/pull/{number}"


def list_open_prs(author: str, limit: int) -> dict:
    """Open pull requests in the repo, optionally only one author's."""
    q = f"repo:{REPO} is:pr is:open"
    if author:
        q += f" author:{author}"
    with _client() as gh:
        r = gh.get("/search/issues", params={"q": q, "per_page": max(1, min(limit, 50)), "sort": "updated"})
        r.raise_for_status()
        items = r.json()["items"]
    return {
        "count": len(items),
        "prs": [
            {
                "number": i["number"],
                "title": i["title"],
                "author": i["user"]["login"],
                "draft": i.get("draft", False),
                "labels": [l["name"] for l in i.get("labels", [])],
                "updated_at": i["updated_at"],
                "url": _pr_link(i["number"]),
            }
            for i in items
        ],
    }


def get_pr_status(number: int) -> dict:
    """Merge state, reviews and check results for one pull request."""
    with _client() as gh:
        r = gh.get(f"/repos/{REPO}/pulls/{number}")
        r.raise_for_status()
        pr = r.json()
        reviews = gh.get(f"/repos/{REPO}/pulls/{number}/reviews", params={"per_page": 100})
        reviews.raise_for_status()
        runs = gh.get(f"/repos/{REPO}/commits/{pr['head']['sha']}/check-runs", params={"per_page": 100})
        runs.raise_for_status()

    latest: dict[str, str] = {}
    for rv in reviews.json():
        if rv["state"] != "COMMENTED":
            latest[rv["user"]["login"]] = rv["state"]

    checks = Counter()
    failing = []
    for run in runs.json().get("check_runs", []):
        state = run["conclusion"] or run["status"]  # queued / in_progress until it concludes
        checks[state] += 1
        if state in ("failure", "timed_out", "action_required"):
            failing.append(run["name"])

    return {
        "number": number,
        "title": pr["title"],
        "author": pr["user"]["login"],
        "state": "merged" if pr.get("merged") else pr["state"],
        "merged_at": pr.get("merged_at"),
        "draft": pr.get("draft", False),
        "mergeable_state": pr.get("mergeable_state"),  # clean, blocked, dirty (conflicts), unstable, ...
        "auto_merge": pr.get("auto_merge") is not None,
        "labels": [l["name"] for l in pr.get("labels", [])],
        "reviews": latest,
        "checks": dict(checks),
        "failing_checks": failing[:10],
        "url": _pr_link(number),
    }


def list_merge_trains(limit: int) -> dict:
    """Recent batch-train pull requests and which PRs each one carries."""
    q = f"repo:{REPO} is:pr author:{TRAIN_BOT}"
    with _client() as gh:
        r = gh.get("/search/issues", params={"q": q, "per_page": max(1, min(limit, 30)), "sort": "created"})
        r.raise_for_status()
        items = r.json()["items"]
    trains = []
    for i in items:
        merged = bool(i.get("pull_request", {}).get("merged_at"))
        trains.append(
            {
                "number": i["number"],
                "state": "merged" if merged else i["state"],
                "created_at": i["created_at"],
                "carries": [int(n) for n in re.findall(r"#(\d+)", i["title"])],
                "url": _pr_link(i["number"]),
            }
        )
    return {"trains": trains}


def get_pr_comments(number: int, last_n: int) -> dict:
    """The latest comments on a pull request (bots explain holds and drops here)."""
    with _client() as gh:
        r = gh.get(f"/repos/{REPO}/issues/{number}/comments", params={"per_page": 100})
        r.raise_for_status()
        comments = r.json()[-max(1, min(last_n, 10)):]
    return {
        "comments": [
            {"author": c["user"]["login"], "at": c["created_at"], "body": c["body"][:600]} for c in comments
        ]
    }


def _schema(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


TOOLS = [
    {
        "name": "list_open_prs",
        "description": "List open pull requests in the repository. Pass an author login to see only that "
        "person's PRs, or an empty string for everyone's.",
        "input_schema": _schema(
            {
                "author": {"type": "string", "description": "GitHub login, or empty for all authors"},
                "limit": {"type": "integer", "description": "How many to return, 1-50"},
            }
        ),
        "strict": True,
    },
    {
        "name": "get_pr_status",
        "description": "Get one pull request's state: merged or open, draft, conflicts (mergeable_state "
        "'dirty'), auto-merge, the latest review per reviewer, and check-run counts with failing check names.",
        "input_schema": _schema({"number": {"type": "integer", "description": "Pull request number"}}),
        "strict": True,
    },
    {
        "name": "list_merge_trains",
        "description": "List recent merge-train pull requests made by the batch-train bot. Each train lands "
        "several PRs together; 'carries' lists them. Use it to tell whether a PR is in a train.",
        "input_schema": _schema({"limit": {"type": "integer", "description": "How many trains, 1-30"}}),
        "strict": True,
    },
    {
        "name": "get_pr_comments",
        "description": "Read the latest comments on a pull request. Bots explain here why a PR was held, "
        "dropped from a train, or sent to the merge queue alone.",
        "input_schema": _schema(
            {
                "number": {"type": "integer", "description": "Pull request number"},
                "last_n": {"type": "integer", "description": "How many recent comments, 1-10"},
            }
        ),
        "strict": True,
    },
]

HANDLERS = {
    "list_open_prs": list_open_prs,
    "get_pr_status": get_pr_status,
    "list_merge_trains": list_merge_trains,
    "get_pr_comments": get_pr_comments,
}
