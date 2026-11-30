from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator

Role = Literal["admin", "approver", "member"]


class RegisterIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)
    tenant_id: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9-]+$")


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    id: int
    email: str
    role: Role
    tenant_id: str


class ChatIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=8000)

    @field_validator("prompt")
    @classmethod
    def strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("prompt must not be blank")
        return v


class ToolCall(BaseModel):
    name: str
    args: dict[str, Any] = {}


class ToolResult(BaseModel):
    name: str
    status: Literal["executed", "pending_approval"]
    risk: Literal["low", "medium", "high"]
    output: Any | None = None
    approval_id: int | None = None


class ChatOut(BaseModel):
    answer: str
    cached: bool = False
    context: list[str] = []
    tool_results: list[ToolResult] = []
    tokens: int = 0


class Finding(BaseModel):
    rule: str
    category: Literal["secret", "sql_injection", "prompt_injection"]
    severity: Literal["medium", "high"]


class ScanOut(BaseModel):
    allowed: bool
    findings: list[Finding]


class DocumentIn(BaseModel):
    content: str = Field(min_length=1, max_length=20000)


class ApprovalOut(BaseModel):
    id: int
    tool: str
    args: dict[str, Any]
    risk: str
    status: str
    requested_by: str
    decided_by: str | None = None
    created_at: datetime
    result: Any | None = None
