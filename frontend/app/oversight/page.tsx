"use client";

import { useState } from "react";
import { useSession } from "@/components/session";
import { Problem, Shell } from "@/components/shell";
import { api } from "@/lib/api";
import { plural } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { listed, plain, type Catalog, type Policies, type Simulation } from "@/lib/model";
import type { AppOut, Condition, PolicyOut } from "@/lib/types";

const OPERATOR: Record<string, string> = {
  eq: "is",
  ne: "is not",
  in: "is one of",
  not_in: "is none of",
  gt: "is more than",
  lt: "is less than",
  contains: "contains",
  in_network: "is in the network",
  not_in_network: "is outside the network",
};
const ATTRIBUTE: Record<string, string> = {
  "app.verified": "the app is checked",
  "app.age_days": "the age of the app in days",
  "app.name": "the name of the app",
  "grant.age_days": "the age of the pact in days",
  reads_today: "looks today",
  hour: "the hour (UTC)",
  ip: "the address of the caller",
};
const named = (attribute: string) => ATTRIBUTE[attribute] ?? `the ${attribute}`;

export default function OversightPage() {
  return (
    <Shell title="Oversight" lead="Rules here can only refuse access that a person allowed. They never open anything, and no role can read anybody’s data.">
      <Body />
    </Shell>
  );
}

function Body() {
  const { user } = useSession();
  const admin = user?.role === "admin";
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-12">
      <Rules admin={admin} />
      <Simulator />
      <Applications admin={admin} />
      <Record />
    </div>
  );
}

const phrase = (c: Condition) =>
  c.attribute === "app.verified"
    ? `the app is ${(c.value === true) === (c.operator === "eq") ? "" : "not "}checked`
    : `${named(c.attribute)} ${OPERATOR[c.operator] ?? c.operator} ${Array.isArray(c.value) ? c.value.join(", ") : `“${c.value}”`}`;

function Rules({ admin }: { admin: boolean }) {
  const rules = useApi<Policies>("/admin/policies");
  const { busy, error, run } = useAction();
  const change = (action: () => Promise<unknown>) =>
    run(async () => {
      await action();
      await rules.reload();
    });
  return (
    <section>
      <h2>Rules</h2>
      <Problem message={rules.error ?? error} />
      <ul className="mt-3 grid gap-3">
        {rules.data?.policies.map((rule: PolicyOut) => {
          const { id, ...body } = rule;
          return (
            <li key={id} className={`slip flex flex-wrap items-center justify-between gap-4 px-6 py-4 ${rule.enabled ? "" : "opacity-65"}`}>
              <div className="min-w-64 grow basis-96">
                <p className="font-semibold">{rule.explanation}</p>
                <p className="text-soft">
                  Refuses {rule.actions.length ? listed(rule.actions, "or") : "any access"} to{" "}
                  {rule.resources.length ? listed(rule.resources, "or") : "anything"} when{" "}
                  {listed((rule.when as unknown as Condition[]).map(phrase))}.
                </p>
              </div>
              {admin ? (
                <span className="flex gap-4">
                  <button
                    className="link"
                    disabled={busy}
                    onClick={() => change(() => api(`/admin/policies/${id}`, { method: "PUT", json: { ...body, enabled: !rule.enabled } }))}
                  >
                    {rule.enabled ? "Switch off" : "Switch on"}
                  </button>
                  <button className="link" disabled={busy} onClick={() => change(() => api(`/admin/policies/${id}`, { method: "DELETE" }))}>
                    Delete
                  </button>
                </span>
              ) : (
                <span>{rule.enabled ? "On" : "Off"}</span>
              )}
            </li>
          );
        })}
      </ul>
      {admin && rules.data && <NewRule options={rules.data} done={rules.reload} />}
    </section>
  );
}

function NewRule({ options, done }: { options: Policies; done: () => Promise<void> }) {
  const { data: catalog } = useApi<Catalog>("/catalog");
  const empty = { name: "", explanation: "", resource: "", action: "", attribute: "hour", operator: "lt", value: "" };
  const [form, setForm] = useState(empty);
  const { busy, error, run } = useAction();
  const field = (name: keyof typeof form) => ({
    value: form[name],
    onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
      setForm({ ...form, [name]: event.target.value }),
  });
  const parse = (text: string): unknown => {
    if (["in", "not_in"].includes(form.operator)) return text.split(",").map((part) => scalar(part.trim()));
    return scalar(text);
  };
  return (
    <details className="mt-4">
      <summary className="link w-fit cursor-pointer">Add a rule</summary>
      <form
        className="slip mt-3 grid gap-5 p-6"
        onSubmit={(event) => {
          event.preventDefault();
          void run(async () => {
            await api("/admin/policies", {
              json: {
                name: form.name,
                explanation: form.explanation,
                resources: form.resource ? [form.resource] : [],
                actions: form.action ? [form.action] : [],
                when: [{ attribute: form.attribute, operator: form.operator, value: parse(form.value) }],
              },
            });
            setForm(empty);
            await done();
          });
        }}
      >
        <div className="grid gap-5 sm:grid-cols-2">
          <label className="field">
            Name
            <input required {...field("name")} />
          </label>
          <label className="field">
            What people read when it refuses
            <input required placeholder="Location is not shared at night." {...field("explanation")} />
          </label>
          <label className="field">
            Refuse access to
            <select {...field("resource")}>
              <option value="">Anything</option>
              {Object.entries(catalog ?? {}).map(([id, { label }]) => (
                <option key={id} value={id}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            When an app wants to
            <select {...field("action")}>
              <option value="">See or change it</option>
              <option value="read">See it</option>
              <option value="write">Change it</option>
            </select>
          </label>
        </div>
        <div className="grid gap-5 sm:grid-cols-[1.4fr_1fr_1fr]">
          <label className="field">
            And
            <select {...field("attribute")}>
              {options.attributes.map((a) => (
                <option key={a} value={a}>
                  {named(a)}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            Comparison
            <select {...field("operator")}>
              {options.operators.map((o) => (
                <option key={o} value={o}>
                  {OPERATOR[o] ?? plain(o)}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            Value
            <input required placeholder="6" {...field("value")} />
          </label>
        </div>
        <Problem message={error} />
        <button className="button justify-self-start" disabled={busy}>
          Add rule
        </button>
      </form>
    </details>
  );
}

const scalar = (text: string): string | number | boolean =>
  text === "true" ? true : text === "false" ? false : text !== "" && !Number.isNaN(Number(text)) ? Number(text) : text;

function Simulator() {
  const { data: catalog } = useApi<Catalog>("/catalog");
  const [form, setForm] = useState({ grant_id: "", resource: "documents", action: "read" });
  const [result, setResult] = useState<Simulation>();
  const { busy, error, run } = useAction();
  return (
    <section>
      <h2>Try a pact against the rules</h2>
      <p className="text-soft">Shows each check in order. It reads no data and leaves no trace in the person’s activity.</p>
      <form
        className="slip mt-3 grid items-end gap-5 p-6 sm:grid-cols-[2fr_1fr_1fr_auto]"
        onSubmit={(event) => {
          event.preventDefault();
          void run(async () => setResult(await api<Simulation>("/admin/policies/simulate", { json: form })));
        }}
      >
        <label className="field">
          Reference of the pact
          <input required value={form.grant_id} onChange={(e) => setForm({ ...form, grant_id: e.target.value.trim() })} />
        </label>
        <label className="field">
          Data
          <select value={form.resource} onChange={(e) => setForm({ ...form, resource: e.target.value })}>
            {Object.entries(catalog ?? {}).map(([id, { label }]) => (
              <option key={id} value={id}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Access
          <select value={form.action} onChange={(e) => setForm({ ...form, action: e.target.value })}>
            <option value="read">See</option>
            <option value="write">Change</option>
          </select>
        </label>
        <button className="button" disabled={busy}>
          Try it
        </button>
        <div className="empty:hidden sm:col-span-4">
          <Problem message={error} />
          {result && !error && (
            <div role="status">
              <p className={`text-xl font-bold ${result.allowed ? "text-kept" : "text-seal"}`}>
                {result.allowed ? "✓ Allowed" : "! Refused"}
                <span className="font-normal text-plum">: {result.reason}</span>
              </p>
              <ol className="mt-3 grid gap-1">
                {result.trace.map((step) => (
                  <li key={step.check}>
                    <span className={step.passed ? "text-kept" : "text-seal"}>{step.passed ? "✓" : "✗"}</span> {step.check}
                    {!step.passed && <span className="text-soft">, {step.detail}</span>}
                  </li>
                ))}
              </ol>
            </div>
          )}
        </div>
      </form>
    </section>
  );
}

function Applications({ admin }: { admin: boolean }) {
  const apps = useApi<AppOut[]>("/admin/apps");
  const { busy, error, run } = useAction();
  const change = (id: string, json: object) =>
    run(async () => {
      await api(`/admin/apps/${id}`, { method: "PATCH", json });
      await apps.reload();
    });
  return (
    <section>
      <h2>Apps</h2>
      <Problem message={apps.error ?? error} />
      <ul className="slip mt-3 divide-y-2 divide-fill">
        {apps.data?.map((app) => (
          <li key={app.id} className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1 px-6 py-3">
            <span className="grow">
              <strong>{app.name}</strong> <span className="text-soft">{app.description}</span>
            </span>
            <span className={app.verified && !app.suspended ? "text-kept" : "text-seal"}>
              {app.suspended ? "! Suspended" : app.verified ? "✓ Checked" : "! Not checked"}
            </span>
            {admin && (
              <span className="flex gap-4">
                <button className="link" disabled={busy} onClick={() => void change(app.id, { verified: !app.verified })}>
                  {app.verified ? "Withdraw the check" : "Mark as checked"}
                </button>
                <button className="link" disabled={busy} onClick={() => void change(app.id, { suspended: !app.suspended })}>
                  {app.suspended ? "Lift suspension" : "Suspend"}
                </button>
              </span>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

function Record() {
  const [result, setResult] = useState<{ chains: number; broken: unknown[] }>();
  const { busy, error, run } = useAction();
  return (
    <section className="slip flex flex-wrap items-center justify-between gap-4 p-6">
      <div>
        <h2>Activity records of everybody</h2>
        <p role="status" className="text-soft">
          {!result
            ? "Check that no entry was changed or removed, without reading any of them."
            : result.broken.length
              ? `! ${plural(result.broken.length, "record")} of ${result.chains} no longer match.`
              : `✓ ${plural(result.chains, "record")} checked. Nothing was changed.`}
        </p>
        <Problem message={error} />
      </div>
      <button className="button" disabled={busy} onClick={() => run(async () => setResult(await api("/admin/audit/verify")))}>
        Check all records
      </button>
    </section>
  );
}
