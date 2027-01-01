"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { RequireUser, useSession } from "./session";

export function Seal({ size = 34 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" aria-hidden="true" className="shrink-0">
      {/* A wax seal has an uneven edge. */}
      <path
        d="M24 2c4 0 5 3 9 4s7 1 9 5-1 6 1 10 4 5 2 9-5 3-8 6-2 7-6 9-6-1-10 0-6 2-10-1-2-6-5-9-6-3-5-8 4-5 4-9-1-7 3-10 6 0 9-2 3-4 7-4z"
        fill="#a8154f"
      />
      <path d="M15.500 24.500l6 6 11-13" fill="none" stroke="#fff" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Shell({ title, lead, children }: { title: string; lead?: string; children: React.ReactNode }) {
  return (
    <RequireUser>
      <Bar />
      <main className="mx-auto max-w-5xl px-4 pb-24 pt-8 sm:px-6">
        <h1>{title}</h1>
        {lead && <p className="mt-2 max-w-[62ch] text-soft">{lead}</p>}
        <div className="mt-8">{children}</div>
      </main>
    </RequireUser>
  );
}

function Bar() {
  const { user, signOut } = useSession();
  const pathname = usePathname();
  const tabs: [string, string][] = [
    ["/", "Pacts"],
    ["/vault", "My data"],
    ["/activity", "Activity"],
    ["/apps", "For developers"],
  ];
  if (user?.role === "admin" || user?.role === "auditor") tabs.push(["/oversight", "Oversight"]);
  return (
    <header className="mx-auto flex max-w-5xl flex-wrap items-center gap-x-7 gap-y-2 px-4 pt-5 sm:px-6">
      <Link href="/" className="flex items-center gap-2 text-2xl font-bold tracking-tight">
        <Seal /> DataPact
      </Link>
      <nav aria-label="Main" className="flex flex-wrap gap-1">
        {tabs.map(([href, label]) => (
          <Link
            key={href}
            href={href}
            aria-current={pathname === href ? "page" : undefined}
            className="rounded-full px-3 py-1 hover:bg-slip/60 aria-[current=page]:bg-plum aria-[current=page]:text-white"
          >
            {label}
          </Link>
        ))}
      </nav>
      <button className="link ml-auto" title={user?.email} onClick={() => void signOut()}>
        Sign out
      </button>
    </header>
  );
}

export function Problem({ message }: { message: string | undefined }) {
  return message ? (
    <p role="alert" className="error">
      {message}
    </p>
  ) : null;
}
