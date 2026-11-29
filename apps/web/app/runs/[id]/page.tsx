"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { DiffView } from "@/components/diff-view";
import { api, type Run } from "@/lib/api";

type Gate = { passed?: boolean; hard_block?: boolean; reasons?: string[] };
type EventRow = { type: string; payload: Record<string, unknown> };
type RunView = Run & { diff: string; events: EventRow[] };
const FINISHED = new Set(["completed", "failed", "gave_up", "cancelled"]);

export default function RunPage() {
  const params = useParams<{ id: string }>();
  const [run, setRun] = useState<Run | null>(null);
  const [events, setEvents] = useState<EventRow[]>([]);
  const [diff, setDiff] = useState("");
  const [comment, setComment] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let stopped = false;
    let timer = 0;
    async function poll() {
      try {
        const current = await api<RunView>(`/runs/${params.id}/view`);
        if (stopped) return;
        setRun(current);
        setDiff(current.diff);
        setEvents(current.events);
        if (FINISHED.has(current.status)) window.clearInterval(timer);
      } catch (err) {
        if (!stopped) setError(err instanceof Error ? err.message : "Could not load the run");
      }
    }
    void poll();
    timer = window.setInterval(() => void poll(), 1000);
    return () => {
      stopped = true;
      window.clearInterval(timer);
    };
  }, [params.id]);

  const gate = events.find((event) => event.type === "gate")?.payload as Gate | undefined;
  const approval = events.find((event) => event.type === "approval_requested");
  const proposed = typeof approval?.payload.payload === "object" && approval.payload.payload ? approval.payload.payload as { diff?: string; gate?: Gate; repro_report?: { outcome: string }[]; after_target?: { outcome: string }[] } : undefined;
  const shownDiff = diff || proposed?.diff || "";
  const shownGate = gate ?? proposed?.gate;

  async function decide(decision: "approve" | "changes" | "reject") {
    setError("");
    try {
      await api(`/runs/${params.id}/approval`, { method: "POST", body: JSON.stringify({ decision, comment }) });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval failed");
    }
  }

  return (
    <main className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="font-mono text-xs uppercase tracking-widest text-pine">Run</p>
          <h1 className="font-serif text-4xl">{run?.status ?? "Loading…"}</h1>
        </div>
        {run?.pull_request ? (
          <a className="rounded bg-pine px-3 py-2 text-sm text-white" href={run.pull_request.url}>
            Pull request #{run.pull_request.number}
          </a>
        ) : null}
      </div>
      {error ? <p role="alert" className="text-rust">{error}</p> : null}
      {run?.error ? <p className="text-rust">{run.error}</p> : null}
      <section className="grid gap-4 lg:grid-cols-[240px_1fr]">
        <div className="space-y-3">
          <h2 className="font-medium">Timeline</h2>
          {events.length === 0 ? <p className="text-sm text-muted">Waiting for the first event.</p> : null}
          <ol className="space-y-2 text-sm">
            {events.map((event, index) => (
              <li key={`${event.type}-${index}`} className="rounded border border-line bg-card px-3 py-2">
                <span className="font-mono text-xs">{event.type}</span>
              </li>
            ))}
          </ol>
          <h2 className="font-medium">Tests</h2>
          <p className="text-sm">Before: {proposed?.repro_report?.[0]?.outcome ?? "not recorded"}</p>
          <p className="text-sm">After: {proposed?.after_target?.[0]?.outcome ?? "not recorded"}</p>
          <h2 className="font-medium">Gate</h2>
          {shownGate ? (
            <ul className="space-y-1 text-sm">
              <li>{shownGate.passed ? "Passed" : "Blocked"}</li>
              {(shownGate.reasons ?? []).map((reason) => (
                <li key={reason}>{reason}</li>
              ))}
              {(shownGate.reasons ?? []).length === 0 ? <li>No blocking reasons.</li> : null}
            </ul>
          ) : (
            <p className="text-sm text-muted">The gate has not reported yet.</p>
          )}
        </div>
        <div className="space-y-4">
          <h2 className="font-medium">Diff</h2>
          <DiffView diff={shownDiff} />
          {run?.status === "waiting_approval" ? (
            <form className="space-y-3 rounded-lg border border-line bg-card p-4" onSubmit={(event) => event.preventDefault()}>
              <label className="block text-sm">
                Comment
                <textarea className="mt-1 w-full rounded border border-line bg-paper p-2" value={comment} onChange={(event) => setComment(event.target.value)} />
              </label>
              <div className="flex flex-wrap gap-2">
                <button type="button" onClick={() => void decide("approve")} className="rounded bg-pine px-3 py-2 text-sm text-white">Approve</button>
                <button type="button" onClick={() => void decide("changes")} className="rounded border border-line px-3 py-2 text-sm">Request changes</button>
                <button type="button" onClick={() => void decide("reject")} className="rounded border border-rust px-3 py-2 text-sm text-rust">Reject</button>
              </div>
            </form>
          ) : null}
        </div>
      </section>
    </main>
  );
}
