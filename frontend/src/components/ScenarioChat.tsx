import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  CheckCircle2,
  MessageSquare,
  RotateCcw,
  Send,
} from "lucide-react";
type Reply = {
  status: string;
  message: string;
  draft: any[];
  mode: string;
  question?: {
    step: number;
    rule?: number;
    freeform?: boolean;
    placeholder?: string;
    field: string;
    options: { value: string; label: string; detail: string }[];
  };
  scenario?: any;
  assumptions?: string[];
  sources?: string[];
};
export default function ScenarioChat({
  scenario,
  schemaFiles = {},
  onApply,
}: {
  scenario: any;
  schemaFiles?: Record<string, Record<string, string>>;
  onApply: (scenario: any, message: string) => void;
}) {
  const [messages, setMessages] = useState<
      { role: "user" | "assistant"; content: string }[]
    >([]),
    [draft, setDraft] = useState<any[]>([]),
    [reply, setReply] = useState<Reply | null>(null),
    [text, setText] = useState(""),
    [answer, setAnswer] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [llm, setLlm] = useState(false),
    [available, setAvailable] = useState(false),
    [applied, setApplied] = useState(false);
  const log = useRef<HTMLDivElement>(null),
    version = useRef(0);
  const architecture = JSON.stringify({
    nodes: scenario.nodes,
    edges: scenario.edges,
    rps: scenario.rps,
    schemaFiles,
  });
  useEffect(() => {
    version.current++;
    setDraft([]);
    setReply(null);
    setApplied(false);
    setBusy(false);
    if (messages.length)
      setMessages((m) =>
        [
          ...m,
          {
            role: "assistant" as const,
            content:
              "The architecture or request rate changed. Describe or resend the scenario so I can validate it against the current board.",
          },
        ].slice(-16),
      );
  }, [architecture]);
  useEffect(() => {
    fetch("/api/cloud/chat/capabilities")
      .then((r) => r.json())
      .then((v) => {
        setAvailable(!!v.llm_available);
        setLlm(!!v.llm_available);
      })
      .catch(() => {});
  }, []);
  useEffect(() => {
    log.current?.scrollTo({
      top: log.current.scrollHeight,
      behavior: "instant",
    });
  }, [messages, busy]);
  async function send(
    message = text,
    choice?: { step: number; rule?: number; field: string; value: string },
  ) {
    const epoch = version.current;
    setBusy(true);
    setError("");
    setApplied(false);
    const history = [
      ...messages,
      { role: "user" as const, content: message },
    ].slice(-16);
    setMessages(history);
    setText("");
    setAnswer("");
    try {
      const r = await fetch("/api/cloud/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          scenario: { ...scenario, injections: [] },
          schema_files: schemaFiles,
          message,
          history: messages.slice(-16),
          draft,
          choice,
          use_llm: llm,
        }),
      });
      const value = await r.json();
      if (!r.ok)
        throw Error(
          typeof value.detail === "string"
            ? value.detail
            : JSON.stringify(value.detail),
        );
      if (epoch !== version.current) return;
      setReply(value);
      setDraft(value.draft);
      setMessages(
        [
          ...history,
          { role: "assistant" as const, content: value.message },
        ].slice(-16),
      );
    } catch (e) {
      if (epoch === version.current) setError((e as Error).message);
    } finally {
      if (epoch === version.current) setBusy(false);
    }
  }
  return (
    <section
      className="scenario-chat"
      aria-label="Architecture fault conversation"
    >
      <header>
        <span>
          <MessageSquare size={16} /> DESIGN AN EXPERIMENT
        </span>
        <button
          aria-label="New fault conversation"
          onClick={() => {
            version.current++;
            setMessages([]);
            setDraft([]);
            setReply(null);
            setError("");
            setBusy(false);
            setApplied(false);
          }}
        >
          <RotateCcw size={14} />
        </button>
      </header>
      <p className="chat-intro">
        Describe what should go wrong. I’ll check the services, ask what’s
        missing, and build the story with you.
      </p>
      <div className="chat-log" ref={log} role="log" aria-live="polite">
        {!messages.length && (
          <div className="chat-suggestions">
            {[
              "Break the caching time limit",
              "Make the RDS table return an error when called",
              "Freeze autoscaling during a traffic surge",
            ].map((p) => (
              <button
                key={p}
                disabled={busy || !scenario.nodes.length}
                onClick={() => send(p)}
              >
                {p}
                <ArrowRight size={12} />
              </button>
            ))}
          </div>
        )}
        {messages.map((m, i) => (
          <article className={"chat-message " + m.role} key={i}>
            <small>{m.role === "user" ? "YOU" : "FAULTLINE"}</small>
            <p>{m.content}</p>
          </article>
        ))}
        {busy && <p className="chat-thinking">Checking your architecture…</p>}
      </div>
      {error && (
        <p className="chat-error" role="alert">
          {error}
        </p>
      )}
      {reply?.question && !busy && (
        <div className="chat-choices" aria-label="Compatible choices">
          {reply.question.options.map((o) => (
            <button
              key={o.value}
              onClick={() =>
                send(o.label, {
                  step: reply.question!.step,
                  rule: reply.question!.rule,
                  field: reply.question!.field,
                  value: o.value,
                })
              }
            >
              <strong>{o.label}</strong>
              <small>{o.detail}</small>
              <ArrowRight size={13} />
            </button>
          ))}
          {reply.question.freeform && (
            <form
              className="chat-answer"
              onSubmit={(e) => {
                e.preventDefault();
                void send(answer, {
                  step: reply.question!.step,
                  rule: reply.question!.rule,
                  field: reply.question!.field,
                  value: answer,
                });
              }}
            >
              <input
                aria-label="Custom scenario detail"
                placeholder={reply.question.placeholder}
                value={answer}
                maxLength={550}
                onChange={(e) => setAnswer(e.target.value)}
              />
              <button type="submit" disabled={!answer.trim()}>
                Use this detail <ArrowRight size={13} />
              </button>
            </form>
          )}
        </div>
      )}
      {reply?.status === "ready" && (
        <div className="chat-plan">
          <span>
            <CheckCircle2 size={14} /> Validated scenario · {draft.length} step
            {draft.length === 1 ? "" : "s"}
          </span>
          {draft.map((s, i) => (
            <div className="chat-step" key={i}>
              <strong>
                {i + 1}. {s.program?.title || s.kind.replaceAll("_", " ")}
              </strong>
              <small>
                +{s.start}s → +{s.start + s.duration}s ·{" "}
                {(s.strength * 100).toFixed(0)}% affected
              </small>
              <div>
                <label>
                  Start · s
                  <input
                    type="number"
                    min={3}
                    max={90}
                    value={s.start}
                    onChange={(e) => {
                      setDraft((d) =>
                        d.map((v, j) =>
                          j === i ? { ...v, start: +e.target.value } : v,
                        ),
                      );
                      setApplied(false);
                    }}
                  />
                </label>
                <label>
                  Duration · s
                  <input
                    type="number"
                    min={5}
                    max={120}
                    value={s.duration}
                    onChange={(e) => {
                      setDraft((d) =>
                        d.map((v, j) =>
                          j === i ? { ...v, duration: +e.target.value } : v,
                        ),
                      );
                      setApplied(false);
                    }}
                  />
                </label>
                <label>
                  Affected · %
                  <input
                    type="number"
                    min={5}
                    max={100}
                    value={Math.round(s.strength * 100)}
                    onChange={(e) => {
                      setDraft((d) =>
                        d.map((v, j) =>
                          j === i
                            ? { ...v, strength: +e.target.value / 100 }
                            : v,
                        ),
                      );
                      setApplied(false);
                    }}
                  />
                </label>
              </div>
              {s.program && (
                <section
                  className="behavior-contract"
                  aria-label="Custom behavior contract"
                >
                  <small>
                    {s.program.protocol.toUpperCase()} · CALL RESPONSE PROGRAM
                  </small>
                  {s.program.rules.map((rule: any, ri: number) => (
                    <article key={ri}>
                      <strong>
                        {rule.operation} {rule.resource}
                      </strong>
                      <p>
                        {rule.caller
                          ? `Caller: ${rule.caller}. `
                          : "Any connected caller. "}
                        Every {rule.every_n} qualifying call(s), after{" "}
                        {rule.after_calls} calls.
                      </p>
                      {rule.actions.map((a: any, ai: number) => (
                        <div className="behavior-response" key={ai}>
                          <b>{a.code || a.type.toUpperCase()}</b>
                          <span>
                            {a.message || a.type}
                            {a.delay_ms > 0 ? ` · ${a.delay_ms} ms` : ""}
                          </span>
                        </div>
                      ))}
                    </article>
                  ))}
                  <p className="behavior-workload">
                    Declared workload:{" "}
                    {s.program.traffic
                      .map(
                        (p: any) =>
                          `${Math.round(p.share * 100)}% ${p.operation} ${p.resource}${p.caller ? ` from ${p.caller}` : ""}`,
                      )
                      .join("; ")}
                    . Other calls pass unchanged by this rule.
                  </p>
                  <small>
                    Refine any selector, response, call count or workload share
                    in chat.
                  </small>
                </section>
              )}
              {s.kind === "cache_expiry" && (
                <label>
                  Assumed baseline cache hit rate · %
                  <input
                    type="number"
                    min={0}
                    max={99}
                    value={Math.round(s.baseline_hit_rate * 100)}
                    onChange={(e) => {
                      setDraft((d) =>
                        d.map((v, j) =>
                          j === i
                            ? { ...v, baseline_hit_rate: +e.target.value / 100 }
                            : v,
                        ),
                      );
                      setApplied(false);
                    }}
                  />
                </label>
              )}
            </div>
          ))}
          <details>
            <summary>Model assumptions & references</summary>
            {reply.assumptions?.map((a) => (
              <p key={a}>{a}</p>
            ))}
            {reply.sources?.map((s, i) => (
              <a key={s} href={s} target="_blank" rel="noreferrer">
                Service behavior reference {i + 1} ↗
              </a>
            ))}
          </details>
          <button
            className="apply-scenario"
            disabled={busy || applied}
            onClick={async () => {
              setBusy(true);
              setError("");
              const epoch = version.current;
              try {
                const r = await fetch("/api/cloud/chat", {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({
                    scenario: { ...scenario, injections: [] },
                    schema_files: schemaFiles,
                    draft,
                    choice: {
                      step: 0,
                      field: "target",
                      value: draft[0].target,
                    },
                    use_llm: false,
                  }),
                });
                const v = await r.json();
                if (epoch !== version.current) return;
                if (!r.ok || v.status !== "ready")
                  throw Error(
                    v.message || "This scenario needs clarification.",
                  );
                onApply(v.scenario, v.message);
                setReply(v);
                setDraft(v.draft);
                setMessages((m) =>
                  [
                    ...m,
                    {
                      role: "assistant" as const,
                      content: "Updated plan: " + v.message,
                    },
                  ].slice(-16),
                );
                setApplied(true);
              } catch (e) {
                if (epoch === version.current) setError((e as Error).message);
              } finally {
                if (epoch === version.current) setBusy(false);
              }
            }}
          >
            {applied ? "Scenario applied" : "Use this scenario"}
            <ArrowRight size={14} />
          </button>
        </div>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void send();
        }}
      >
        <textarea
          aria-label="Agent instruction"
          value={text}
          maxLength={2000}
          onChange={(e) => setText(e.target.value)}
          placeholder="e.g. Fail every third SELECT on orders with 42P01; keep INSERT working…"
        />
        <div className="chat-compose-footer">
          <label>
            <input
              type="checkbox"
              checked={llm}
              disabled={!available || busy}
              onChange={(e) => setLlm(e.target.checked)}
            />{" "}
            {available ? "Use LLM" : "Local parser · LLM not configured"}
          </label>
          <button
            disabled={busy || !text.trim() || !scenario.nodes.length}
            type="submit"
            aria-label="Send fault message"
          >
            <Send size={15} />
          </button>
        </div>
      </form>
      <small className="chat-scope">
        Validated model, not live cloud changes. Unsupported mechanisms are
        explained, never silently replaced.
      </small>
    </section>
  );
}
