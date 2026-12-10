"""PR status agent: reads GitHub and writes the "Open PRs: status update" post.

Run once from the command line:
    python agent.py "status of PRs by velalagan-pixel"
"""

import json
import os
import sys
from datetime import datetime, timedelta, timezone

import anthropic

from tools import HANDLERS, TOOLS

MODEL = os.environ.get("AGENT_MODEL", "claude-opus-5-5")
MAX_TURNS = 25

SYSTEM = """You write the status update a team posts in Slack about their open pull requests.

Look the PRs up with the tools; never guess a state. For each PR asked about, check get_pr_status,
and check list_merge_trains to see whether a train carries it. When a PR looks stuck (approved but
in no train, dropped from a train, a red check), read its latest comments for the bot's reason.

Write the post like this:
Open PRs: status update (<date>, <time> IST)
then groups, each with a count, leaving out empty ones:
- Merged
- In a train (name the train)
- Approved, waiting for a train
- Needs attention (conflicts, failing required checks, changes requested, draft): say what is needed and from whom
One line per PR: <url|#number> short title: the state in plain words. No jargon like mergeable_state.

If you cannot find a PR or a tool fails, say so in the post rather than leaving it out."""


def _now_ist() -> str:
    return datetime.now(timezone(timedelta(hours=5, minutes=30))).strftime("%d %b, %H:%M")


def run(messages: list[dict], client: anthropic.Anthropic | None = None) -> tuple[str, list[dict]]:
    """Run the agent on a conversation. Returns the reply and the tool calls it made."""
    client = client or anthropic.Anthropic()
    convo = list(messages)
    calls: list[dict] = []
    system = SYSTEM + f"\n\nIt is now {_now_ist()} IST."

    for _ in range(MAX_TURNS):
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=system,
            tools=TOOLS,
            messages=convo,
            thinking={"type": "adaptive"},
            output_config={"effort": "medium"},
            # If Claude declines, the same request re-runs on a fallback model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )

        if response.stop_reason == "refusal":
            return "I can't help with that request.", calls
        if response.stop_reason == "max_tokens":
            return "The update got too long to finish. Ask about fewer PRs at a time.", calls

        convo.append({"role": "assistant", "content": response.content})
        if response.stop_reason != "tool_use":
            text = "".join(b.text for b in response.content if b.type == "text")
            return text.strip(), calls

        results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            calls.append({"tool": block.name, "input": block.input})
            try:
                output = HANDLERS[block.name](**block.input)
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": json.dumps(output)})
            except Exception as exc:  # report the failure to Claude instead of crashing
                results.append(
                    {"type": "tool_result", "tool_use_id": block.id, "content": f"{type(exc).__name__}: {exc}", "is_error": True}
                )
        convo.append({"role": "user", "content": results})

    return "I stopped after too many steps. Ask about fewer PRs at a time.", calls


if __name__ == "__main__":
    question = " ".join(sys.argv[1:]) or "Give me the status update for all open PRs by velalagan-pixel."
    reply, tool_calls = run([{"role": "user", "content": question}])
    print(reply)
    print(f"\n({len(tool_calls)} tool calls)", file=sys.stderr)
