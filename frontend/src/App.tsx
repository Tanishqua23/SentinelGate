import { FormEvent, useState } from "react";
import { Approval, Summary, decide, getApprovals, getSummary, login } from "./api";
import { usePolling } from "./usePolling";

function Stat({ label, value, sub, tone }: { label: string; value: string | number; sub?: string; tone?: "bad" | "good" }) {
  return (
    <div className={`card stat ${tone ?? ""}`}>
      <span className="label">{label}</span>
      <span className="value">{value}</span>
      {sub && <span className="sub">{sub}</span>}
    </div>
  );
}

function Dashboard({ token, onLogout }: { token: string; onLogout: () => void }) {
  const metrics = usePolling<Summary>(() => getSummary(token), 2000);
  const approvals = usePolling<Approval[]>(() => getApprovals(token), 2000);
  const [busy, setBusy] = useState<number | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  async function act(id: number, action: "approve" | "reject") {
    setBusy(id); setActionError(null);
    try { await decide(token, id, action); approvals.refresh(); }
    catch (e) { setActionError((e as Error).message); }
    finally { setBusy(null); }
  }

  const m = metrics.data;
  return (
    <main>
      <header>
        <h1>🛡️ AegisGateway <small>Observability Console</small></h1>
        <span className={`pill ${metrics.error ? "bad" : "good"}`}>{metrics.error ? "offline" : "live · 2s"}</span>
        <button className="ghost" onClick={onLogout}>Sign out</button>
      </header>
      {metrics.error && <p className="error">{metrics.error}</p>}
      <section className="grid">
        <Stat label="Latency p50" value={`${m?.latency_ms.p50 ?? 0} ms`} sub={`${m?.latency_ms.samples ?? 0} samples`} />
        <Stat label="Latency p95" value={`${m?.latency_ms.p95 ?? 0} ms`} />
        <Stat label="Cache hit rate" value={`${Math.round((m?.cache.hit_rate ?? 0) * 100)}%`} sub={`${m?.cache.hits ?? 0} hits / ${m?.cache.misses ?? 0} misses`} tone="good" />
        <Stat label="Tokens used" value={(m?.tokens ?? 0).toLocaleString()} />
        <Stat label="Guardrail blocks" value={m?.blocked ?? 0} tone={m && m.blocked > 0 ? "bad" : undefined} />
        <Stat label="Rate-limited" value={m?.rate_limited ?? 0} />
      </section>

      <section className="card">
        <h2>Pending approvals <span className="count">{approvals.data?.length ?? 0}</span></h2>
        {actionError && <p className="error">{actionError}</p>}
        {approvals.data?.length === 0 && <p className="muted">No high-risk agent actions waiting. 🎉</p>}
        <ul className="list">
          {approvals.data?.map((a) => (
            <li key={a.id}>
              <div>
                <strong>{a.tool}</strong> <span className={`pill ${a.risk === "high" ? "bad" : ""}`}>{a.risk}</span>
                <code>{JSON.stringify(a.args)}</code>
                <span className="muted">requested by {a.requested_by}</span>
              </div>
              <div className="actions">
                <button disabled={busy === a.id} className="approve" onClick={() => act(a.id, "approve")}>Approve</button>
                <button disabled={busy === a.id} className="reject" onClick={() => act(a.id, "reject")}>Reject</button>
              </div>
            </li>
          ))}
        </ul>
      </section>

      <section className="card">
        <h2>Recent guardrail events</h2>
        {m?.recent_blocks.length === 0 && <p className="muted">Nothing blocked yet.</p>}
        <ul className="list">
          {m?.recent_blocks.map((e, i) => (
            <li key={i}>
              <div>
                {e.findings.map((f) => <span key={f.rule} className={`pill ${f.severity === "high" ? "bad" : ""}`}>{f.category}: {f.rule}</span>)}
                <span className="muted">{e.user} · {e.tenant}</span>
              </div>
              <span className="muted">{new Date(e.ts * 1000).toLocaleTimeString()}</span>
            </li>
          ))}
        </ul>
      </section>
    </main>
  );
}

export default function App() {
  const [token, setToken] = useState<string | null>(() => sessionStorage.getItem("aegis_token"));
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    try {
      const t = await login(String(f.get("email")), String(f.get("password")));
      sessionStorage.setItem("aegis_token", t); setToken(t); setError(null);
    } catch (err) { setError((err as Error).message); }
  }
  const logout = () => { sessionStorage.removeItem("aegis_token"); setToken(null); };

  if (!token) {
    return (
      <form className="card login" onSubmit={submit}>
        <h1>🛡️ AegisGateway</h1>
        <input name="email" type="email" placeholder="Email" required autoFocus />
        <input name="password" type="password" placeholder="Password" required />
        {error && <p className="error">{error}</p>}
        <button type="submit">Sign in</button>
      </form>
    );
  }
  return <Dashboard token={token} onLogout={logout} />;
}
