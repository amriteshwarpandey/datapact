"use client";

import { useState } from "react";
import { Problem, Shell } from "@/components/shell";
import { api } from "@/lib/api";
import { plural } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import type { AppOut, AppSecret } from "@/lib/types";

export default function AppsPage() {
  return (
    <Shell title="For developers" lead="Register an app, send people to DataPact with OAuth 2.0, and read only what they agreed to.">
      <Apps />
    </Shell>
  );
}

function Apps() {
  const apps = useApi<(AppOut & { active_consents: number })[]>("/apps");
  const [secret, setSecret] = useState<AppSecret>();
  const { busy, error, run } = useAction();
  return (
    <div className="grid gap-5">
      <Problem message={apps.error ?? error} />
      {secret && (
        <div role="status" className="slip border-2 border-kept p-6">
          <h2>Secrets of {secret.name}</h2>
          <p>Copy them now. They are not shown again, and older ones stop working.</p>
          <dl className="mt-3 grid gap-3">
            {[
              ["Client secret", secret.client_secret],
              ["Webhook secret", secret.webhook_secret],
            ].map(([name, value]) => (
              <div key={name}>
                <dt className="text-soft">{name}</dt>
                <dd>
                  <code className="select-all break-all">{value}</code>
                </dd>
              </div>
            ))}
          </dl>
        </div>
      )}
      {apps.data?.length === 0 && <p>You have no apps yet. Register the first one below.</p>}
      {apps.data?.map((app) => (
        <section key={app.id} className="slip p-6">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <h2>{app.name}</h2>
              <p className="text-soft">{app.description}</p>
            </div>
            <button
              className="button quiet"
              disabled={busy}
              onClick={() =>
                run(async () => setSecret(await api<AppSecret>(`/apps/${app.id}/rotate-secret`, { method: "POST" })))
              }
            >
              New secrets
            </button>
          </div>
          <dl className="mt-4 flex flex-wrap gap-x-10 gap-y-3">
            <div>
              <dt className="text-soft">Client ID</dt>
              <dd>
                <code>{app.client_id}</code>
              </dd>
            </div>
            <div>
              <dt className="text-soft">Return addresses</dt>
              {app.redirect_uris.map((uri) => (
                <dd key={uri}>{uri}</dd>
              ))}
            </div>
            <div>
              <dt className="text-soft">In use by</dt>
              <dd>{plural(app.active_consents, "person", "people")}</dd>
            </div>
            <div>
              <dt className="text-soft">Status</dt>
              <dd>{app.suspended ? "! Suspended" : app.verified ? "✓ Checked" : "Waiting to be checked"}</dd>
            </div>
          </dl>
        </section>
      ))}
      <Register
        done={async (created) => {
          setSecret(created);
          await apps.reload();
          window.scrollTo({ top: 0 });
        }}
      />
    </div>
  );
}

function Register({ done }: { done: (app: AppSecret) => Promise<void> }) {
  const empty = { name: "", description: "", website: "", redirect: "", webhook_url: "" };
  const [form, setForm] = useState(empty);
  const { busy, error, run } = useAction();
  const field = (name: keyof typeof form) => ({
    value: form[name],
    onChange: (event: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [name]: event.target.value }),
  });
  return (
    <form
      className="slip grid gap-5 p-6"
      onSubmit={(event) => {
        event.preventDefault();
        const { redirect, ...rest } = form;
        void run(async () => {
          await done(await api<AppSecret>("/apps", { json: { ...rest, redirect_uris: [redirect] } }));
          setForm(empty);
        });
      }}
    >
      <h2>Register an app</h2>
      <div className="grid gap-5 sm:grid-cols-2">
        <label className="field">
          Name
          <input required {...field("name")} />
        </label>
        <label className="field">
          What it does, in a few words
          <input required {...field("description")} />
        </label>
        <label className="field content-start">
          Return address
          <input required type="url" placeholder="https://app.example.com/callback" {...field("redirect")} />
          <span className="hint">People go back there after they decide.</span>
        </label>
        <label className="field content-start">
          Webhook address, if you want one
          <input type="url" placeholder="https://app.example.com/hooks" {...field("webhook_url")} />
          <span className="hint">We tell it when somebody ends a pact.</span>
        </label>
      </div>
      <Problem message={error} />
      <button className="button justify-self-start" disabled={busy}>
        Register app
      </button>
    </form>
  );
}
