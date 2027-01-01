"use client";

import { useEffect, useMemo, useState } from "react";
import { RequireUser, useSession } from "@/components/session";
import { Sentence } from "@/components/sentence";
import { Problem, Seal } from "@/components/shell";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import { localHour, plain, type Catalog, type ConsentRequest, type Permissions } from "@/lib/model";

export default function ConsentPage() {
  return (
    <RequireUser>
      <main className="mx-auto max-w-2xl px-4 py-10">
        <Ask />
      </main>
    </RequireUser>
  );
}

function Ask() {
  const [query, setQuery] = useState<string>();
  useEffect(() => setQuery(window.location.search), []);
  const { data, error } = useApi<ConsentRequest>(query ? `/oauth/request${query}` : null);
  if (query === "" || error)
    return (
      <div className="slip p-7">
        <h1>This request cannot be shown</h1>
        <p className="mt-3">{error ?? "An app sends you here when it wants to use your data."}</p>
        <p className="mt-1 text-soft">Nothing was shared. Go back to the app and try again.</p>
      </div>
    );
  return data && query ? <Form request={data} params={Object.fromEntries(new URLSearchParams(query))} /> : null;
}

function Form({ request, params }: { request: ConsentRequest; params: Record<string, string> }) {
  const { user } = useSession();
  const { data: catalog } = useApi<Catalog>("/catalog");
  const app = request.application;
  const before = request.replaces?.permissions;
  // Start from what the person agreed to last time. A first request starts empty: every detail is a choice.
  const [fields, setFields] = useState<Record<string, string[]>>(() =>
    Object.fromEntries(request.requested.map((r) => [r.resource, before?.[r.resource] ? (before[r.resource]!.fields ?? r.fields) : []])),
  );
  const [write, setWrite] = useState<Record<string, boolean>>({});
  const [days, setDays] = useState("30");
  const [max, setMax] = useState("");
  const [hours, setHours] = useState<[string, string]>(["", ""]);
  const { busy, error, run } = useAction();

  const permissions = useMemo(() => {
    const result: Permissions = {};
    for (const { resource, actions } of request.requested) {
      const chosen = fields[resource]!;
      const allowed = actions.filter((action) => action === "read" || write[resource]);
      if (chosen.length && allowed.length) result[resource] = { actions: allowed, fields: chosen };
    }
    return result;
  }, [request, fields, write]);

  const decide = (approve: boolean) =>
    run(async () => {
      const timed = hours[0] !== "" && hours[1] !== "";
      const { redirect_to } = await api<{ redirect_to: string }>("/oauth/decision", {
        json: {
          ...params,
          approve,
          permissions: approve ? permissions : {},
          limits: {
            ...(max && { max_reads_per_day: Number(max) }),
            ...(timed && { hours: hours.map(Number) }),
          },
          expires_in_days: days ? Number(days) : null,
        },
      });
      window.location.assign(redirect_to);
    });

  return (
    <form
      className="slip p-7"
      onSubmit={(event) => {
        event.preventDefault();
        void decide(true);
      }}
    >
      <p className="flex items-center justify-between text-soft">
        <span className="flex items-center gap-2 font-bold text-plum">
          <Seal size={26} /> DataPact
        </span>
        {user?.email}
      </p>
      <h1 className="mt-6">{app.name} asks for some of your data</h1>
      <p className="mt-2">
        {app.description}.{" "}
        <strong className={app.verified ? "text-kept" : "text-seal"}>
          {app.verified ? "✓ DataPact checked this app." : "! Nobody has checked this app yet."}
        </strong>
      </p>

      <fieldset className="mt-7 grid gap-5">
        <legend className="mb-3 text-[1.35rem] font-semibold tracking-tight">Choose what it may see</legend>
        {request.requested.map(({ resource, label, fields: all, actions }) => {
          const chosen = fields[resource]!;
          return (
            <div key={resource}>
              <p className="font-semibold">{label}</p>
              <div className="mt-1.5 flex flex-wrap gap-2">
                {all.map((field) => (
                  <label
                    key={field}
                    className="cursor-pointer select-none rounded-full border-2 border-rule px-3.5 py-1 has-checked:border-plum has-checked:bg-plum has-checked:text-white has-focus-visible:outline-3 has-focus-visible:outline-offset-2 has-focus-visible:outline-seal"
                  >
                    <input
                      type="checkbox"
                      className="sr-only"
                      checked={chosen.includes(field)}
                      onChange={(event) =>
                        setFields({
                          ...fields,
                          [resource]: event.target.checked ? [...chosen, field] : chosen.filter((f) => f !== field),
                        })
                      }
                    />
                    {chosen.includes(field) && "✓ "}
                    {plain(field)}
                  </label>
                ))}
              </div>
              {actions.includes("write") && chosen.length > 0 && (
                <label className="mt-2 flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={write[resource] ?? false}
                    onChange={(event) => setWrite({ ...write, [resource]: event.target.checked })}
                  />
                  It may also change these
                </label>
              )}
            </div>
          );
        })}
      </fieldset>

      <div className="mt-7 grid gap-5 sm:grid-cols-2">
        <label className="field">
          For how long
          <select value={days} onChange={(event) => setDays(event.target.value)}>
            <option value="1">One day</option>
            <option value="7">One week</option>
            <option value="30">30 days</option>
            <option value="365">One year</option>
            <option value="">Until I end it</option>
          </select>
        </label>
        <label className="field">
          How many looks a day
          <select value={max} onChange={(event) => setMax(event.target.value)}>
            <option value="">As many as it needs</option>
            {[1, 5, 20, 100].map((n) => (
              <option key={n} value={n}>
                At most {n}
              </option>
            ))}
          </select>
        </label>
        {(["Not before", "Not after"] as const).map((name, i) => (
          <label key={name} className="field">
            {name}
            <select
              value={hours[i]}
              onChange={(event) => {
                // Both ends are needed for a limit, so clearing one clears the other.
                const value = event.target.value;
                setHours(value === "" ? ["", ""] : i === 0 ? [value, hours[1] || String((+value + 12) % 24)] : [hours[0] || String((+value + 12) % 24), value]);
              }}
            >
              <option value="">Any time of day</option>
              {Array.from({ length: 24 }, (_, hour) => hour)
                .sort((a, b) => localHour(a).localeCompare(localHour(b)))
                .map((hour) => (
                  <option key={hour} value={hour}>
                    {localHour(hour)}
                  </option>
                ))}
            </select>
          </label>
        ))}
      </div>

      <div className="mt-8 rounded-xl bg-fill p-5" aria-live="polite">
        <Sentence app={app.name} permissions={permissions} purpose={request.purpose} catalog={catalog} />
        {before && <p className="mt-2 text-soft">This replaces the pact you already have with {app.name}.</p>}
      </div>
      <div className="mt-5">
        <Problem message={error} />
      </div>
      <div className="mt-5 flex flex-wrap items-center gap-3">
        <button className="button seal" disabled={busy || Object.keys(permissions).length === 0}>
          Sign the pact
        </button>
        <button type="button" className="button quiet" disabled={busy} onClick={() => void decide(false)}>
          Refuse
        </button>
        <span className="text-soft">You go back to {request.returns_to}</span>
      </div>
    </form>
  );
}
