export type Project = {
  id?: string;
  name: string;
  runtime: "python" | "node";
  handler: string;
  files: Record<string, string>;
  install_dependencies: boolean;
  revision?: string;
};
export type Span = {
  target: string;
  index: number;
  method: string;
  injected: boolean;
  fault: string;
  transport: string;
  status?: number;
  elapsed_ms: number;
  error?: string;
  source?: { file?: string; line?: number; function?: string; stack?: string };
};
export type Invocation = {
  phase: string;
  index: number;
  request_id: string;
  elapsed_ms: number;
  passed: boolean;
  error?: string;
  stack?: string;
  output?: unknown;
  response?: { status: number; body: string };
  calls: Span[];
  logs: string[];
  checks: { name: string; passed: boolean }[];
  explanations: { kind: string; message: string }[];
};
export type Run = {
  id: string;
  status: string;
  error?: string;
  project: Project;
  invocations: Invocation[];
  passed?: boolean;
  summary?: {
    invocations: number;
    passed: number;
    backend_calls: number;
    max_ms: number;
  };
  experiment: Record<string, unknown>;
};
export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch("/api/experiments" + path, init);
  const b = await r.json();
  if (!r.ok)
    throw Error(
      typeof b.detail === "string" ? b.detail : JSON.stringify(b.detail || b),
    );
  return b;
}
export const json = (body: unknown, method = "POST"): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});
