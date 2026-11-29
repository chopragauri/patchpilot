"use client";

import Link from "next/link";
import { useSyncExternalStore } from "react";

const links = [
  { href: "/repos", label: "Repositories" },
  { href: "/evals", label: "Evals" },
  { href: "/demo", label: "Demo" },
];

function subscribe(onStoreChange: () => void) {
  window.addEventListener("patchpilot-theme", onStoreChange);
  return () => window.removeEventListener("patchpilot-theme", onStoreChange);
}

function snapshot() {
  return document.documentElement.classList.contains("dark");
}

export function Shell({ children }: { children: React.ReactNode }) {
  const dark = useSyncExternalStore(subscribe, snapshot, () => false);

  function toggle() {
    const next = !document.documentElement.classList.contains("dark");
    document.documentElement.classList.toggle("dark", next);
    window.localStorage.setItem("patchpilot-theme", next ? "dark" : "light");
    window.dispatchEvent(new Event("patchpilot-theme"));
  }

  return (
    <div className="min-h-full">
      <header className="border-b border-line">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-4">
          <Link href="/repos" className="font-serif text-xl tracking-tight">
            PatchPilot
          </Link>
          <nav className="flex items-center gap-4 text-sm" aria-label="Primary">
            {links.map((link) => (
              <Link key={link.href} href={link.href} className="hover:text-pine">
                {link.label}
              </Link>
            ))}
            <button type="button" onClick={toggle} className="rounded-full border border-line px-3 py-1">
              {dark ? "Light" : "Dark"}
            </button>
          </nav>
        </div>
      </header>
      <div className="mx-auto max-w-6xl px-4 py-8">{children}</div>
    </div>
  );
}
