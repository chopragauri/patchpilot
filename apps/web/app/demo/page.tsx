"use client";

import { useEffect, useState } from "react";
import { DiffView } from "@/components/diff-view";

type Demo = {
  title: string;
  note: string;
  status: string;
  diff: string;
  repro: string;
  after: string;
  pull_request: string;
};

export default function DemoPage() {
  const [demo, setDemo] = useState<Demo | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    fetch("/demo/run.json")
      .then((response) => {
        if (!response.ok) throw new Error("Demo recording is missing");
        return response.json() as Promise<Demo>;
      })
      .then(setDemo)
      .catch((err: unknown) => setError(err instanceof Error ? err.message : "Could not load the demo"));
  }, []);

  return (
    <main className="space-y-6">
      <div>
        <p className="font-mono text-xs uppercase tracking-widest text-pine">Read only</p>
        <h1 className="font-serif text-4xl">Recorded run</h1>
        <p className="mt-2 max-w-xl text-muted">This page replays a run that already finished. It does not call a model.</p>
      </div>
      {error ? <p role="alert" className="text-rust">{error}</p> : null}
      {demo === null && !error ? <p>Loading the recording…</p> : null}
      {demo ? (
        <section className="space-y-4">
          <h2 className="font-serif text-2xl">{demo.title}</h2>
          <p>{demo.note}</p>
          <p className="text-sm">Status {demo.status}. Before {demo.repro}. After {demo.after}.</p>
          <DiffView diff={demo.diff} />
          <p className="text-sm">Pull request recorded as {demo.pull_request}</p>
        </section>
      ) : null}
    </main>
  );
}
