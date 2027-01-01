"use client";

import { useState } from "react";
import { Problem, Shell } from "@/components/shell";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import { plain, type Catalog } from "@/lib/model";

type Vault = Record<string, Record<string, string>>;

export default function VaultPage() {
  return (
    <Shell title="My data" lead="It is encrypted with a key that only belongs to you. An app sees a detail only if a pact names it.">
      <Body />
    </Shell>
  );
}

function Body() {
  const catalog = useApi<Catalog>("/catalog");
  const vault = useApi<Vault>("/vault");
  return (
    <div className="grid gap-5">
      <Problem message={catalog.error ?? vault.error} />
      {catalog.data &&
        vault.data &&
        Object.entries(catalog.data).map(([resource, { label, fields }]) => (
          <Group key={resource} resource={resource} label={label} fields={fields} values={vault.data![resource] ?? {}} done={vault.reload} />
        ))}
      {vault.data && Object.keys(vault.data).length > 0 && <Erase done={vault.reload} />}
    </div>
  );
}

function Group(props: { resource: string; label: string; fields: string[]; values: Record<string, string>; done: () => Promise<void> }) {
  const { resource, label, fields, values, done } = props;
  const [draft, setDraft] = useState<Record<string, string>>();
  const { busy, error, run } = useAction();
  return (
    <form
      className="slip grid gap-4 p-6 md:grid-cols-[11rem_1fr]"
      onSubmit={(event) => {
        event.preventDefault();
        void run(async () => {
          const filled = Object.fromEntries(Object.entries(draft ?? {}).filter(([, value]) => value.trim()));
          await api(`/vault/${resource}`, { method: "PUT", json: filled });
          await done();
          setDraft(undefined);
        });
      }}
    >
      <div className="flex items-baseline justify-between md:block">
        <h2>{label}</h2>
        {!draft && (
          <button type="button" className="link mt-1" onClick={() => setDraft({ ...values })}>
            Change
          </button>
        )}
      </div>
      {draft ? (
        <div className="grid gap-4">
          <div className="grid gap-4 sm:grid-cols-2">
            {fields.map((field) => (
              <label key={field} className="field">
                <span className="first-letter:uppercase">{plain(field)}</span>
                <input value={draft[field] ?? ""} onChange={(event) => setDraft({ ...draft, [field]: event.target.value })} />
              </label>
            ))}
          </div>
          <Problem message={error} />
          <div className="flex gap-3">
            <button className="button" disabled={busy}>
              Save changes
            </button>
            <button type="button" className="button quiet" onClick={() => setDraft(undefined)}>
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <dl className="grid gap-x-8 gap-y-3 sm:grid-cols-2">
          {fields.map((field) => (
            <div key={field}>
              <dt className="text-soft first-letter:uppercase">{plain(field)}</dt>
              <dd className="break-words font-semibold">{values[field] ?? <span className="font-normal text-soft">Empty</span>}</dd>
            </div>
          ))}
        </dl>
      )}
    </form>
  );
}

function Erase({ done }: { done: () => Promise<void> }) {
  const [word, setWord] = useState("");
  const { busy, error, run } = useAction();
  return (
    <details className="mt-4">
      <summary className="link w-fit cursor-pointer">Erase all my data</summary>
      <form
        className="slip mt-3 grid max-w-xl gap-4 p-6"
        onSubmit={(event) => {
          event.preventDefault();
          void run(async () => {
            await api("/vault", { method: "DELETE" });
            setWord("");
            await done();
          });
        }}
      >
        <p>
          This deletes your data and the key that opens it, and cannot be undone. Your activity record stays: it names
          the details that were seen, never what they said. Older backups of the service keep a copy until they expire.
        </p>
        <label className="field">
          Type “erase” to go ahead
          <input value={word} onChange={(event) => setWord(event.target.value)} autoComplete="off" />
        </label>
        <Problem message={error} />
        <button className="button seal justify-self-start" disabled={busy || word !== "erase"}>
          Erase everything
        </button>
      </form>
    </details>
  );
}
