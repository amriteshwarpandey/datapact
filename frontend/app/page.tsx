"use client";

import { useState } from "react";
import { Sentence, spoken } from "@/components/sentence";
import { Problem, Shell } from "@/components/shell";
import { api } from "@/lib/api";
import { ago, dateTime, plural } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { useLive } from "@/lib/live";
import { localHour, type Catalog, type Pact } from "@/lib/model";

const ENDED: Record<string, string> = { revoked: "You ended it", expired: "It ran out" };

export default function PactsPage() {
  return (
    <Shell title="Your pacts" lead="Each one lets a single app use part of your data. Tear off the stub to end it at once.">
      <Pacts />
    </Shell>
  );
}

function Pacts() {
  const pacts = useApi<Pact[]>("/grants");
  const { data: catalog } = useApi<Catalog>("/catalog");
  const [news, setNews] = useState<string>();
  useLive("/ws", (message) => {
    void pacts.reload();
    if (message.type === "access") setNews(`${message.app} just looked at your ${message.resource}.`);
    if (message.type === "denied") setNews(`${message.app} asked for your ${message.resource} and was refused.`);
  });
  const active = pacts.data?.filter((pact) => pact.status === "active");
  const ended = pacts.data?.filter((pact) => pact.status !== "active");

  return (
    <div className="grid gap-5">
      <Problem message={pacts.error} />
      <p role="status" className="rounded-full bg-plum px-5 py-2 text-white empty:hidden">
        {news}
      </p>
      {active?.length === 0 && (
        <p className="slip p-6">No app can use your data. When one asks, you decide here what it gets.</p>
      )}
      <ul className="grid gap-5">
        {active?.map((pact) => (
          <Slip key={pact.id} pact={pact} catalog={catalog} done={pacts.reload} />
        ))}
      </ul>
      {ended && ended.length > 0 && (
        <section className="mt-8">
          <h2>Ended</h2>
          <ul className="mt-3 grid gap-3">
            {ended.map((pact) => (
              <li key={pact.id} className="border-t-2 border-dotted border-soft/40 pt-3">
                <strong>{pact.application.name}</strong> could see your {spoken(pact.permissions, catalog)}.{" "}
                <span className="text-soft">
                  {ENDED[pact.status] ?? pact.status}
                  {pact.ended_at && ` on ${dateTime(pact.ended_at)}`}.
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function Slip({ pact, catalog, done }: { pact: Pact; catalog: Catalog | undefined; done: () => Promise<void> }) {
  const [asking, setAsking] = useState(false);
  const [torn, setTorn] = useState(false);
  const { busy, error, run } = useAction();
  const { max_reads_per_day: max, hours } = pact.limits;
  const terms = [
    pact.expires_at ? `Ends ${dateTime(pact.expires_at)}` : "No end date",
    max ? `${pact.used_today} of ${max} looks used today` : `${plural(pact.used_today, "look")} today`,
    hours && `Only from ${localHour(hours[0])} to ${localHour(hours[1])}`,
  ].filter(Boolean);

  const end = () =>
    run(async () => {
      await api(`/grants/${pact.id}/revoke`, { method: "POST" });
      setTorn(true);
      await new Promise((resolve) => setTimeout(resolve, 450));
      await done();
    });

  return (
    <li className="grid md:grid-cols-[1fr_13rem]">
      <div className="slip px-7 py-6">
        <Sentence app={pact.application.name} permissions={pact.permissions} purpose={pact.purpose} catalog={catalog} />
        <ul className="mt-4 flex flex-wrap gap-x-6 gap-y-1 text-soft">
          {terms.map((term) => (
            <li key={String(term)}>{term}</li>
          ))}
        </ul>
        <details className="mt-2 text-soft">
          <summary className="link w-fit cursor-pointer">Details</summary>
          <p className="mt-1">
            {pact.application.description}. Signed {dateTime(pact.created_at)}. Reference {pact.id}
          </p>
        </details>
      </div>
      <div className={`slip tear flex flex-col justify-between gap-4 px-6 py-6 ${torn ? "torn" : ""}`}>
        <p className="leading-snug">
          <strong className={pact.application.verified ? "text-kept" : "text-seal"}>
            {pact.application.verified ? "✓ Checked app" : "! Not checked"}
          </strong>
          <span className="block text-soft">{pact.last_used_at ? `Last looked ${ago(pact.last_used_at)}` : "Never looked"}</span>
        </p>
        <Problem message={error} />
        {asking ? (
          <div className="grid gap-2">
            <button className="button seal" disabled={busy} onClick={() => void end()}>
              Yes, end it now
            </button>
            <button className="link" onClick={() => setAsking(false)}>
              Keep it
            </button>
          </div>
        ) : (
          <button className="button quiet" onClick={() => setAsking(true)}>
            End this pact
          </button>
        )}
      </div>
    </li>
  );
}
