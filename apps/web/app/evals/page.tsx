"use client";

import { useEffect, useState } from "react";
import { api, type EvalReport } from "@/lib/api";

export default function EvalsPage() {
  const [report, setReport] = useState<EvalReport | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<EvalReport>("/evals/report")
      .then(setReport)
      .catch((err: unknown) => setError(err instanceof Error ? err.message : "Could not load the report"));
  }, []);

  return (
    <main className="space-y-6">
      <div>
        <p className="font-mono text-xs uppercase tracking-widest text-pine">Held-out</p>
        <h1 className="font-serif text-4xl">Evaluation</h1>
      </div>
      {error ? <p role="alert" className="text-rust">{error}</p> : null}
      {report === null && !error ? <p>Loading the report…</p> : null}
      {report ? (
        <section className="rounded-lg border border-line bg-card p-5">
          <p className="font-serif text-3xl">{report.status}</p>
          {report.reason ? <p className="mt-2 max-w-xl text-muted">{report.reason}</p> : null}
          <dl className="mt-6 grid gap-3 text-sm sm:grid-cols-2">
            <div><dt className="text-muted">Tasks</dt><dd>{report.task_count}</dd></div>
            <div><dt className="text-muted">Split</dt><dd>{report.split}</dd></div>
            <div><dt className="text-muted">Baseline</dt><dd>{report.baseline}</dd></div>
            <div><dt className="text-muted">Prompt</dt><dd>{report.prompt_version}</dd></div>
            <div><dt className="text-muted">Commit</dt><dd className="font-mono">{report.commit_hash.slice(0, 12)}</dd></div>
            <div><dt className="text-muted">Model</dt><dd>{report.model ?? "not configured"}</dd></div>
          </dl>
          {report.status === "not run" ? <p className="mt-4 text-sm">No resolve rate is shown because this split has not been executed.</p> : null}
          {typeof report.resolve_rate === "number" ? <p className="mt-4">Resolve rate {report.resolve_rate} on {report.task_count} tasks.</p> : null}
        </section>
      ) : null}
    </main>
  );
}
