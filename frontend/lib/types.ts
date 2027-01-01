// Generated from the backend's OpenAPI document. Do not edit by hand.

export type AppIn = {
  name: string;
  description?: string;
  website?: string;
  redirect_uris: string[];
  webhook_url?: string;
};

export type AppOut = {
  id: string;
  name: string;
  description: string;
  website: string;
  verified: boolean;
  client_id: string;
  redirect_uris: string[];
  webhook_url: string;
  suspended: boolean;
  created_at: string;
};

export type AppPublic = {
  id: string;
  name: string;
  description: string;
  website: string;
  verified: boolean;
};

export type AppSecret = {
  id: string;
  name: string;
  description: string;
  website: string;
  verified: boolean;
  client_id: string;
  redirect_uris: string[];
  webhook_url: string;
  suspended: boolean;
  created_at: string;
  client_secret: string;
  webhook_secret: string;
};

export type Condition = {
  attribute: string;
  operator: string;
  value: unknown;
};

export type DecisionIn = {
  client_id: string;
  redirect_uri: string;
  response_type: "code";
  scope: string;
  state?: string;
  code_challenge: string;
  code_challenge_method: "S256";
  purpose: string;
  approve: boolean;
  permissions?: Record<string, Permission>;
  limits?: Limits;
  expires_in_days?: number | null;
};

export type EventOut = {
  seq: number;
  ts: string;
  kind: string;
  actor: string;
  grant_id: string | null;
  resource: string | null;
  detail: Record<string, unknown>;
  hash: string;
};

export type GrantOut = {
  id: string;
  status: string;
  purpose: string;
  permissions: Record<string, unknown>;
  limits: Record<string, unknown>;
  created_at: string;
  expires_at: string | null;
  ended_at: string | null;
  last_used_at: string | null;
  application: AppPublic;
};

export type Limits = {
  max_reads_per_day?: number | null;
  hours?: [number, number] | null;
};

export type LoginIn = {
  email: string;
  password: string;
};

export type ModerateIn = {
  verified?: boolean | null;
  suspended?: boolean | null;
};

export type Permission = {
  actions: ("read" | "write")[];
  fields?: string[] | null;
};

export type PolicyIn = {
  name: string;
  explanation: string;
  resources?: ("profile" | "location" | "documents" | "activity" | "preferences")[];
  actions?: ("read" | "write")[];
  when: Condition[];
  enabled?: boolean;
};

export type PolicyOut = {
  id: string;
  name: string;
  explanation: string;
  resources: string[];
  actions: string[];
  when: Record<string, unknown>[];
  enabled: boolean;
};

export type RegisterIn = {
  email: string;
  name: string;
  password: string;
};

export type SessionOut = {
  access_token: string;
  token_type?: string;
  user: UserOut;
};

export type SimulateIn = {
  grant_id: string;
  resource: "profile" | "location" | "documents" | "activity" | "preferences";
  action?: "read" | "write";
  ip?: string;
  at?: string | null;
};

export type UserOut = {
  id: string;
  email: string;
  name: string;
  role: string;
};
