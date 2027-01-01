import type { AppPublic, GrantOut, PolicyOut } from "./types";

export type Catalog = Record<string, { label: string; fields: string[] }>;
export type Permissions = Record<string, { actions: string[]; fields: string[] | null }>;
export type Limits = { max_reads_per_day?: number; hours?: [number, number] };
export type Pact = Omit<GrantOut, "permissions" | "limits"> & {
  permissions: Permissions;
  limits: Limits;
  application: AppPublic;
  used_today: number;
};
export type ConsentRequest = {
  application: Omit<AppPublic, "id">;
  purpose: string;
  returns_to: string;
  requested: { resource: string; label: string; fields: string[]; actions: string[] }[];
  replaces: { permissions: Permissions } | null;
};
export type Policies = { attributes: string[]; operators: string[]; policies: PolicyOut[] };
export type Simulation = {
  allowed: boolean;
  reason: string;
  trace: { check: string; passed: boolean; detail: string }[];
};

/** birth_date is stored that way, people read "birth date". */
export const plain = (field: string) => field.replaceAll("_", " ");

export function listed(words: string[], last = "and"): string {
  return words.length < 2 ? (words[0] ?? "") : `${words.slice(0, -1).join(", ")} ${last} ${words.at(-1)}`;
}

const HISTORY: Record<string, string> = {
  logins: "login history",
  purchases: "purchase history",
  searches: "search history",
};

/** The fields behind a permission, named so that they make sense without their group. */
export function fieldNames(resource: string, permission: Permissions[string], catalog: Catalog | undefined): string[] {
  const fields = permission.fields ?? catalog?.[resource]?.fields ?? [];
  return fields.map((field) => {
    if (resource === "documents") return `${plain(field)} document`;
    return HISTORY[field] ?? plain(field);
  });
}

/** Hours are stored in UTC. Show them on the reader's own clock. */
export function localHour(utcHour: number): string {
  const at = new Date();
  at.setUTCHours(utcHour % 24, 0, 0, 0);
  return at.toLocaleTimeString("en", { hour: "2-digit", minute: "2-digit", hour12: false });
}
