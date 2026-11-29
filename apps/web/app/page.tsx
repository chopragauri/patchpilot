export default function Home() {
  return (
    <main className="mx-auto flex min-h-full w-full max-w-3xl flex-col gap-6 px-6 py-16">
      <p className="font-mono text-sm text-accent">PatchPilot</p>
      <h1 className="text-4xl font-semibold tracking-tight">
        A failing test, a small patch, then your approval.
      </h1>
      <p className="max-w-xl text-lg leading-8">
        Pick an issue from a repository you own. The agent reproduces it, edits
        the code in a sandbox, and waits before opening a pull request.
      </p>
    </main>
  );
}
