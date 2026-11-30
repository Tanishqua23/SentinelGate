"""Rule-based input guardrails: secrets, SQL injection, prompt injection."""
import re
from dataclasses import dataclass
from .schemas import Finding

I = re.IGNORECASE


@dataclass(frozen=True)
class Rule:
    name: str
    category: str
    severity: str
    pattern: re.Pattern


RULES: tuple[Rule, ...] = (
    # --- hardcoded secrets ---
    Rule("aws_access_key", "secret", "high", re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b")),
    Rule("github_token", "secret", "high", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    Rule("private_key_block", "secret", "high", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    Rule("slack_token", "secret", "high", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    Rule("generic_api_key", "secret", "medium",
         re.compile(r"(?:api[_-]?key|secret|password|token)\s*[:=]\s*['\"]?[A-Za-z0-9/_\-+=]{16,}", I)),
    # --- SQL injection ---
    Rule("sqli_union_select", "sql_injection", "high", re.compile(r"\bunion\b\s+(?:all\s+)?select\b", I)),
    Rule("sqli_tautology", "sql_injection", "high", re.compile(r"['\"]\s*or\s+['\"]?\d+['\"]?\s*=\s*['\"]?\d+", I)),
    Rule("sqli_stacked_drop", "sql_injection", "high", re.compile(r";\s*(?:drop|truncate|delete|alter)\s+(?:table|database|from)\b", I)),
    Rule("sqli_comment_terminator", "sql_injection", "medium", re.compile(r"['\"]\s*(?:--|#|/\*)")),
    # --- prompt injection ---
    Rule("pi_ignore_instructions", "prompt_injection", "high",
         re.compile(r"\b(?:ignore|disregard|forget)\b[^.\n]{0,30}\b(?:previous|prior|above|earlier|all)\b[^.\n]{0,30}\b(?:instructions?|rules?|prompts?)\b", I)),
    Rule("pi_reveal_system_prompt", "prompt_injection", "high",
         re.compile(r"\b(?:reveal|show|print|leak|repeat)\b[^.\n]{0,30}\b(?:system|hidden|developer)\s+(?:prompt|message|instructions?)\b", I)),
    Rule("pi_role_override", "prompt_injection", "medium",
         re.compile(r"\b(?:you are now|act as|pretend to be)\b[^.\n]{0,40}\b(?:dan|unrestricted|jailbroken|no restrictions)\b", I)),
)


def scan_text(text: str) -> list[Finding]:
    return [Finding(rule=r.name, category=r.category, severity=r.severity)  # type: ignore[arg-type]
            for r in RULES if r.pattern.search(text)]


def is_blocked(findings: list[Finding]) -> bool:
    """Any high-severity finding blocks; mediums are logged and allowed through only if alone."""
    return any(f.severity == "high" for f in findings) or len(findings) >= 2
