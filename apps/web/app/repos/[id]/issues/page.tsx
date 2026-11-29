"use client";

import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, type Issue } from "@/lib/api";

export default function IssuesPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const [issues, setIssues] = useState<Issue[] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");

  useEffect(() => {
    api<{ issues: Issue[] }>(`/repos/${params.id}/issues`)
      .then((body) => setIssues(body.issues))
      .catch((err: unknown) => setError(err instanceof Error ? err.message : "Could not load issues"));
  }, [params.id]);

  async function start(issueId: string) {
    setBusy(issueId);
    setError("");
    try {
      const run = await api<{ id: string }>("/runs", {
        method: "POST",
        body: JSON.stringify({ repository_id: params.id, issue_id: issueId }),
      });
      router.push(`/runs/${run.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start the run");
      setBusy("");
    }
  }

  return (
    <main className="space-y-6">
      <h1 className="font-serif text-4xl">Issues</h1>
      {error ? <p role="alert" className="text-rust">{error}</p> : null}
      {issues === null && !error ? <p>Loading issues…</p> : null}
      {issues?.length === 0 ? <p className="text-muted">This repository has no open issues in PatchPilot.</p> : null}
      <ul className="space-y-3">
        {issues?.map((issue) => (
          <li key={issue.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-card px-4 py-3">
            <div>
              <p className="font-medium">#{issue.number} {issue.title}</p>
              <p className="text-sm text-muted">{issue.state}</p>
            </div>
            <button type="button" disabled={busy === issue.id} onClick={() => void start(issue.id)} className="rounded bg-ink px-3 py-2 text-sm text-paper disabled:opacity-60">
              {busy === issue.id ? "Starting…" : "Start run"}
            </button>
          </li>
        ))}
      </ul>
    </main>
  );
}
