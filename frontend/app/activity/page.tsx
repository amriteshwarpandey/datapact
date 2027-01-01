"use client";

import { useState } from "react";
import { Problem, Shell } from "@/components/shell";
import { api } from "@/lib/api";
import { dateTime, plural } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { useLive } from "@/lib/live";
import { listed, plain } from "@/lib/model";
import type { EventOut } from "@/lib/types";

export default function ActivityPage() {
  return (
    <Shell title="Activity" lead="Every look at your data, every refusal and every change of a pact.">
      <Activity />
    </Shell>
  );
}

function tell(event: EventOut): { text: string; note?: string; refused?: boolean } {
  const d = event.detail as Record<string, string & string[]>;
  const fields = Array.isArray(d.fields) && d.fields.length ? listed(d.fields.map(plain)) : plain(event.resource ?? "data");
  switch (event.kind) {
    case "access":
      return { text: `${event.actor} ${d.action === "write" ? "changed" : "saw"} your ${fields}` };
    case "denied":
      return { text: `${event.actor} asked for your ${plain(event.resource ?? "data")} and was refused`, note: d.reason, refused: true };
    case "granted":
      return { text: `You signed a pact with ${d.app}`, note: d.purpose };
    case "revoked":
    case "expired":
      return { text: `The pact with ${d.app ?? event.actor} ended`, note: d.reason };
    case "token_reuse":
      return { text: `A stolen key of ${d.app ?? event.actor} was stopped`, note: "The pact was ended to be safe.", refused: true };
    case "vault":
      return { text: d.change === "erased" ? "You erased all your data" : `You changed your ${fields}` };
    default:
      return { text: plain(event.kind) };
  }
}

function Activity() {
  const first = useApi<EventOut[]>("/activity?limit=50");
  const [older, setOlder] = useState<EventOut[]>([]);
  const [end, setEnd] = useState(false);
  const check = useAction();
  const more = useAction();
  const [result, setResult] = useState<{ intact: boolean; events: number; broken_at: number | null }>();
  useLive("/ws", () => void first.reload());

  // A reload moves the first page forward, so entries can appear in both parts.
  const seen = new Set<number>();
  const events = [...(first.data ?? []), ...older].filter((e) => !seen.has(e.seq) && seen.add(e.seq));
  const last = events.at(-1);

  return (
    <div className="grid gap-6">
      <div className="slip flex flex-wrap items-center justify-between gap-4 p-6">
        <div>
          <h2>{result ? (result.intact ? "✓ The record is complete" : "! The record was changed") : "Has anyone changed this record?"}</h2>
          <p className="max-w-[60ch] text-soft">
            {!result
              ? "Each entry carries a fingerprint of the one before it. Removing or editing an entry breaks the chain."
              : result.intact
                ? `All ${plural(result.events, "entry", "entries")} still match their fingerprints.`
                : `The chain breaks at entry ${result.broken_at}. Do not trust what comes after it.`}
          </p>
        </div>
        <button className="button" disabled={check.busy} onClick={() => check.run(async () => setResult(await api("/activity/verify")))}>
          Check the record
        </button>
      </div>
      <Problem message={first.error ?? check.error ?? more.error} />
      <ol className="slip divide-y-2 divide-fill">
        {events.map((event) => {
          const { text, note, refused } = tell(event);
          return (
            <li key={event.seq} className="grid gap-x-6 px-6 py-3 md:grid-cols-[1fr_auto]">
              <p className={refused ? "font-semibold text-seal" : "font-semibold"}>
                {text}
                {note && <span className="block font-normal text-plum">{note}</span>}
              </p>
              <p className="text-soft md:text-right">
                {dateTime(event.ts)}
                <span className="block text-[0.95rem]" title={event.hash}>
                  Entry {event.seq}, fingerprint {event.hash.slice(0, 8)}
                </span>
              </p>
            </li>
          );
        })}
      </ol>
      {last && last.seq > 1 && !end && (
        <button
          className="button quiet justify-self-start"
          disabled={more.busy}
          onClick={() =>
            more.run(async () => {
              const next = await api<EventOut[]>(`/activity?limit=50&before=${last.seq}`);
              if (next.length === 0) setEnd(true);
              setOlder([...older, ...next]);
            })
          }
        >
          Show older entries
        </button>
      )}
    </div>
  );
}
