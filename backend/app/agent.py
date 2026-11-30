"""LLM client abstraction, tool registry, and risk-based approval policy."""
import re
from dataclasses import dataclass
from typing import Any, Callable, Protocol
from .schemas import ToolCall


class LLMClient(Protocol):
    def complete(self, prompt: str, context: list[str]) -> tuple[str, list[ToolCall], int]: ...


class MockLLM:
    """Deterministic stand-in so the gateway runs offline. Implement LLMClient to plug in a real provider."""

    def complete(self, prompt: str, context: list[str]):
        calls: list[ToolCall] = []
        low = prompt.lower()
        if m := re.search(r"delete (?:the )?(?:records?|rows?) (?:for|of) (\S+)", low):
            calls.append(ToolCall(name="delete_records", args={"target": m.group(1)}))
        if m := re.search(r"refund (?:order )?#?(\d+)", low):
            calls.append(ToolCall(name="refund_payment", args={"order_id": int(m.group(1))}))
        if m := re.search(r"email (\S+@\S+)", low):
            calls.append(ToolCall(name="send_email", args={"to": m.group(1)}))
        if "search" in low or "find" in low:
            calls.append(ToolCall(name="search_docs", args={"query": prompt[:200]}))
        grounding = f" Based on {len(context)} retrieved document(s)." if context else ""
        answer = f"Processed your request.{grounding}"
        tokens = (len(prompt) + sum(len(c) for c in context) + len(answer)) // 4
        return answer, calls, max(tokens, 1)


@dataclass(frozen=True)
class Tool:
    name: str
    risk: str  # low | medium | high
    fn: Callable[[dict], Any]


def _search_docs(args: dict) -> Any:
    return {"matches": 0, "query": args.get("query", "")}


def _send_email(args: dict) -> Any:
    return {"queued": True, "to": args.get("to")}


def _delete_records(args: dict) -> Any:
    return {"deleted": True, "target": args.get("target")}


def _refund_payment(args: dict) -> Any:
    return {"refunded": True, "order_id": args.get("order_id")}


TOOLS: dict[str, Tool] = {t.name: t for t in (
    Tool("search_docs", "low", _search_docs),
    Tool("send_email", "medium", _send_email),
    Tool("delete_records", "high", _delete_records),
    Tool("refund_payment", "high", _refund_payment),
)}

# Medium-risk tools run automatically; only HIGH goes to the human approval queue.
APPROVAL_REQUIRED = {"high"}


def requires_approval(tool: Tool) -> bool:
    return tool.risk in APPROVAL_REQUIRED
