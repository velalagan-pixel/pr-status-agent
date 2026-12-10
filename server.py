"""OpenAI-compatible HTTP endpoint for the agent, so a simulator can talk to it.

    uvicorn server:app --port 8080
    POST /v1/chat/completions  {"messages": [{"role": "user", "content": "..."}]}
"""

import time
import uuid

from fastapi import FastAPI
from pydantic import BaseModel

from agent import MODEL, run

app = FastAPI(title="PR status agent")


class Message(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    messages: list[Message]
    model: str | None = None


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.post("/v1/chat/completions")
def chat(req: ChatRequest) -> dict:
    # The agent keeps its own system prompt; caller system messages are ignored.
    convo = [{"role": m.role, "content": m.content} for m in req.messages if m.role in ("user", "assistant")]
    reply, calls = run(convo)
    return {
        "id": f"chatcmpl-{uuid.uuid4().hex[:12]}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": MODEL,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": reply}, "finish_reason": "stop"}],
        "tool_calls_made": calls,
    }
