import hashlib
import json
import time
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from redis import Redis
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import db as dbm
from .agent import MockLLM, TOOLS, LLMClient, requires_approval
from .config import get_settings
from .db import Approval, User, get_db
from .guardrails import is_blocked, scan_text
from .metrics import Metrics
from .rag import VectorStore, build_store
from .ratelimit import SlidingWindowLimiter
from .schemas import (ApprovalOut, ChatIn, ChatOut, DocumentIn, RegisterIn, Role, ScanOut,
                      TokenOut, ToolResult, UserOut)
from .security import (create_access_token, get_current_user, hash_password, require_roles,
                       verify_password)

MAX_UPLOAD_BYTES = 256 * 1024


def create_app(redis: Redis | None = None, llm: LLMClient | None = None,
               store: VectorStore | None = None) -> FastAPI:
    s = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        dbm.init_db()
        if app.state.store is None:
            app.state.store = build_store(dbm.engine, s.embedding_dim)
        yield

    app = FastAPI(title="AegisGateway", version="1.0.0", lifespan=lifespan)
    app.state.redis = redis or Redis.from_url(s.redis_url, decode_responses=True)
    app.state.llm = llm or MockLLM()
    app.state.store = store
    app.state.metrics = Metrics(app.state.redis)
    app.state.limiter = SlidingWindowLimiter(app.state.redis, s.rate_limit_requests, s.rate_limit_window_seconds)

    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins.split(","),
                       allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def latency_middleware(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        ms = (time.perf_counter() - start) * 1000
        path = request.url.path
        if path.startswith("/v1") and not path.startswith("/v1/metrics"):
            app.state.metrics.record_latency(ms)
        response.headers["X-Process-Time-Ms"] = f"{ms:.2f}"
        return response

    def rate_limit(user: User = Depends(get_current_user)) -> User:
        res = app.state.limiter.check(user.tenant_id)
        if not res.allowed:
            app.state.metrics.record_rate_limited()
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Tenant rate limit exceeded",
                                headers={"Retry-After": str(res.retry_after)})
        return user

    def guard(text: str, user: User) -> None:
        findings = scan_text(text)
        if findings and is_blocked(findings):
            app.state.metrics.record_block(user.tenant_id, user.email, [f.model_dump() for f in findings])
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, {
                "error": "blocked_by_guardrails", "findings": [f.model_dump() for f in findings]})

    # ---------------- health & auth ----------------
    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    @app.post("/v1/auth/register", response_model=UserOut, status_code=201)
    def register(body: RegisterIn, db: Session = Depends(get_db)):
        if db.scalar(select(User).where(User.email == body.email)):
            raise HTTPException(409, "Email already registered")
        first = db.scalar(select(User).where(User.tenant_id == body.tenant_id)) is None
        user = User(email=body.email, password_hash=hash_password(body.password),
                    tenant_id=body.tenant_id, role="admin" if first else "member")
        db.add(user)
        db.commit()
        return UserOut(id=user.id, email=user.email, role=user.role, tenant_id=user.tenant_id)  # type: ignore[arg-type]

    @app.post("/v1/auth/token", response_model=TokenOut)
    def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
        user = db.scalar(select(User).where(User.email == form.username))
        if not user or not verify_password(form.password, user.password_hash):
            raise HTTPException(401, "Incorrect email or password")
        return TokenOut(access_token=create_access_token(user))

    @app.get("/v1/me", response_model=UserOut)
    def me(user: User = Depends(get_current_user)):
        return UserOut(id=user.id, email=user.email, role=user.role, tenant_id=user.tenant_id)  # type: ignore[arg-type]

    @app.patch("/v1/users/{user_id}/role", response_model=UserOut)
    def set_role(user_id: int, role: Role, admin: User = Depends(require_roles("admin")),
                 db: Session = Depends(get_db)):
        target = db.get(User, user_id)
        if not target or target.tenant_id != admin.tenant_id:
            raise HTTPException(404, "User not found")
        target.role = role
        db.commit()
        return UserOut(id=target.id, email=target.email, role=target.role, tenant_id=target.tenant_id)  # type: ignore[arg-type]

    # ---------------- guardrails ----------------
    @app.post("/v1/scan", response_model=ScanOut)
    async def scan_file(file: UploadFile = File(...), user: User = Depends(rate_limit)):
        raw = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(raw) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "File too large")
        findings = scan_text(raw.decode("utf-8", errors="ignore"))
        blocked = is_blocked(findings)
        if blocked:
            app.state.metrics.record_block(user.tenant_id, user.email, [f.model_dump() for f in findings])
        return ScanOut(allowed=not blocked, findings=findings)

    # ---------------- RAG ----------------
    @app.post("/v1/documents", status_code=201)
    def add_document(body: DocumentIn, user: User = Depends(require_roles("admin"))):
        guard(body.content, user)
        app.state.store.add(user.tenant_id, body.content)
        return {"status": "indexed"}

    # ---------------- chat / agent ----------------
    @app.post("/v1/chat", response_model=ChatOut)
    def chat(body: ChatIn, user: User = Depends(rate_limit), db: Session = Depends(get_db)):
        guard(body.prompt, user)
        m: Metrics = app.state.metrics
        key = "cache:" + hashlib.sha256(f"{user.tenant_id}:{body.prompt}".encode()).hexdigest()
        if cached := app.state.redis.get(key):
            m.record_cache(True)
            return ChatOut(**{**json.loads(cached), "cached": True})
        m.record_cache(False)

        context = app.state.store.search(user.tenant_id, body.prompt)
        answer, calls, tokens = app.state.llm.complete(body.prompt, context)
        m.record_tokens(user.tenant_id, tokens)

        results: list[ToolResult] = []
        for call in calls:
            tool = TOOLS.get(call.name)
            if tool is None:
                continue  # never execute tools the registry doesn't know about
            if requires_approval(tool):
                ap = Approval(tenant_id=user.tenant_id, tool=tool.name, args_json=json.dumps(call.args),
                              risk=tool.risk, requested_by=user.email)
                db.add(ap)
                db.commit()
                results.append(ToolResult(name=tool.name, status="pending_approval", risk=tool.risk,  # type: ignore[arg-type]
                                          approval_id=ap.id))
            else:
                results.append(ToolResult(name=tool.name, status="executed", risk=tool.risk,  # type: ignore[arg-type]
                                          output=tool.fn(call.args)))
        out = ChatOut(answer=answer, context=context, tool_results=results, tokens=tokens)
        if not results:  # never replay side-effecting responses from cache
            app.state.redis.setex(key, s.cache_ttl_seconds, out.model_dump_json())
        return out

    # ---------------- approvals (human-in-the-loop) ----------------
    def _out(a: Approval) -> ApprovalOut:
        return ApprovalOut(id=a.id, tool=a.tool, args=a.args, risk=a.risk, status=a.status,
                           requested_by=a.requested_by, decided_by=a.decided_by,
                           created_at=a.created_at, result=a.result)

    @app.get("/v1/approvals", response_model=list[ApprovalOut])
    def list_approvals(status_: str = "pending", user: User = Depends(require_roles("admin", "approver")),
                       db: Session = Depends(get_db)):
        q = select(Approval).where(Approval.tenant_id == user.tenant_id)
        if status_ != "all":
            q = q.where(Approval.status == status_)
        return [_out(a) for a in db.scalars(q.order_by(Approval.id.desc()).limit(100))]

    def _decide(approval_id: int, approve: bool, user: User, db: Session) -> ApprovalOut:
        a = db.get(Approval, approval_id)
        if not a or a.tenant_id != user.tenant_id:
            raise HTTPException(404, "Approval not found")
        if a.status != "pending":
            raise HTTPException(409, f"Already {a.status}")
        if a.requested_by == user.email:
            raise HTTPException(403, "Requesters cannot decide their own approvals")  # four-eyes principle
        a.status, a.decided_by = ("approved" if approve else "rejected"), user.email
        if approve:
            a.result_json = json.dumps(TOOLS[a.tool].fn(a.args))
            a.status = "executed"
        db.commit()
        return _out(a)

    @app.post("/v1/approvals/{approval_id}/approve", response_model=ApprovalOut)
    def approve(approval_id: int, user: User = Depends(require_roles("admin", "approver")),
                db: Session = Depends(get_db)):
        return _decide(approval_id, True, user, db)

    @app.post("/v1/approvals/{approval_id}/reject", response_model=ApprovalOut)
    def reject(approval_id: int, user: User = Depends(require_roles("admin", "approver")),
               db: Session = Depends(get_db)):
        return _decide(approval_id, False, user, db)

    # ---------------- observability ----------------
    @app.get("/v1/metrics/summary")
    def metrics_summary(user: User = Depends(require_roles("admin", "approver"))):
        return app.state.metrics.summary()

    return app


app = create_app()
