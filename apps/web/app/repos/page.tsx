"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { api, type Repository } from "@/lib/api";

export default function ReposPage() {
  const [repos, setRepos] = useState<Repository[]>([]);
  const [error, setError] = useState("");
  const [userId, setUserId] = useState("111");
  const [login, setLogin] = useState("gauri");
  const dev = process.env.NEXT_PUBLIC_ENVIRONMENT !== "production";

  async function load() {
    setError("");
    try {
      const body = await api<{ repositories: Repository[] }>("/repos");
      setRepos(body.repositories);
    } catch (err) {
      setRepos([]);
      setError(err instanceof Error ? err.message : "Could not load repositories");
    }
  }

  useEffect(() => {
    if (!window.localStorage.getItem("patchpilot-token")) return;
    let cancelled = false;
    api<{ repositories: Repository[] }>("/repos")
      .then((body) => {
        if (!cancelled) setRepos(body.repositories);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Could not load repositories");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function signIn(event: FormEvent) {
    event.preventDefault();
    const response = await api<{ token: string }>("/auth/dev/token", {
      method: "POST",
      body: JSON.stringify({ github_user_id: userId, github_login: login }),
    });
    window.localStorage.setItem("patchpilot-token", response.token);
    await load();
  }

  async function seed() {
    await api("/dev/seed", { method: "POST" });
    await load();
  }

  return (
    <main className="space-y-8">
      <div>
        <p className="font-mono text-xs uppercase tracking-widest text-pine">Allowlist</p>
        <h1 className="font-serif text-4xl">Repositories you can repair</h1>
      </div>
      {dev ? (
        <form onSubmit={signIn} className="flex flex-wrap items-end gap-3 rounded-lg border border-line bg-card p-4">
          <label className="text-sm">
            GitHub user id
            <input className="mt-1 block rounded border border-line bg-paper px-2 py-1" value={userId} onChange={(event) => setUserId(event.target.value)} />
          </label>
          <label className="text-sm">
            Login
            <input className="mt-1 block rounded border border-line bg-paper px-2 py-1" value={login} onChange={(event) => setLogin(event.target.value)} />
          </label>
          <button type="submit" className="rounded bg-pine px-3 py-2 text-sm text-white">
            Dev sign in
          </button>
          <button type="button" onClick={() => void seed()} className="rounded border border-line px-3 py-2 text-sm">
            Seed local task
          </button>
        </form>
      ) : null}
      {error ? <p role="alert" className="text-rust">{error}</p> : null}
      {repos.length === 0 ? <p className="text-muted">No repositories yet. Sign in and seed the local task, or connect a GitHub App install.</p> : null}
      <ul className="grid gap-3">
        {repos.map((repo) => (
          <li key={repo.id}>
            <Link href={`/repos/${repo.id}/issues`} className="block rounded-lg border border-line bg-card px-4 py-3 hover:border-pine">
              <span className="font-medium">{repo.owner}/{repo.name}</span>
              <span className="ml-3 text-sm text-muted">{repo.allowlisted ? "allowlisted" : "not allowlisted"}</span>
            </Link>
          </li>
        ))}
      </ul>
    </main>
  );
}
