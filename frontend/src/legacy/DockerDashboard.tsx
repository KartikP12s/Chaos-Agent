import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { ReactFlow, Background, Handle, Position } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  Activity,
  ArrowDownToLine,
  ArrowRight,
  ArrowUpRight,
  AudioLines,
  Box,
  Braces,
  Check,
  CheckCheck,
  ChevronDown,
  ChevronRight,
  CircleDot,
  Code2,
  Database,
  ExternalLink,
  FileCode2,
  FlaskConical,
  GitBranch,
  Layers,
  LayoutDashboard,
  Loader2,
  LockKeyhole,
  Network,
  Play,
  Plus,
  Radio,
  Settings2,
  ShieldCheck,
  Square,
  Terminal,
  Waypoints,
  X,
  Zap,
} from "lucide-react";
import SpotlightCard from "../components/react-bits/SpotlightCard";
import DecryptedText from "../components/react-bits/DecryptedText";

type Sample = {
  index: number;
  timestamp: string;
  status: number;
  error: string | null;
  latency_ms: number;
};
type Run = {
  id: string;
  created_at: string;
  state: string;
  mode: string;
  verified: boolean;
  error?: string;
  spec: {
    hypothesis: string;
    acceptance: string;
    duration_seconds: number;
    samples: number;
  };
  events: { time: string; state: string; message: string }[];
  metrics: Record<string, Sample[]>;
  summary: Record<
    string,
    { requests: number; p95_ms: number; success_rate: number; timeouts: number }
  >;
  diagnosis: null | { cause: string; evidence: string[]; uncertainty: string };
  patch: string | null;
  cleanup_errors?: string[];
};
type Status = {
  lab: { status: string; fault_active: boolean };
  active_run: string | null;
};
const terminal = ["verified", "failed", "stopped", "interrupted"];
const stages = [
  "baseline",
  "injecting",
  "diagnosing",
  "patching",
  "verifying",
  "recovering",
  "finalizing",
  "verified",
];
const formatState = (state: string) => state.replaceAll("_", " ");
async function api(path: string, body?: unknown) {
  const response = await fetch(
    "/api" + path,
    body === undefined
      ? undefined
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
  );
  if (!response.ok) {
    const data = await response.json();
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : "Request could not be validated",
    );
  }
  return response.json();
}
function ServiceNode({
  data,
}: {
  data: {
    icon: string;
    title: string;
    subtitle: string;
    active?: boolean;
    fault?: boolean;
  };
}) {
  const Icon =
    data.icon === "database"
      ? Database
      : data.icon === "proxy"
        ? Waypoints
        : data.icon === "app"
          ? Box
          : Braces;
  return (
    <div className={`service-node ${data.fault ? "fault" : ""}`}>
      <Handle type="target" position={Position.Left} />
      <div className="node-top">
        <span className="node-icon">
          <Icon size={20} />
        </span>
        <i
          className={
            data.fault ? "amber-dot" : data.active ? "green-dot" : "gray-dot"
          }
        />
      </div>
      <strong>{data.title}</strong>
      <small>{data.subtitle}</small>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}
const nodeTypes = { service: ServiceNode };
function Architecture({ online, fault }: { online: boolean; fault: boolean }) {
  const nodes = [
    {
      id: "client",
      type: "service",
      position: { x: 0, y: 50 },
      data: {
        icon: "client",
        title: "Observer",
        subtitle: "HTTP · 1.2s deadline",
        active: online,
      },
    },
    {
      id: "app",
      type: "service",
      position: { x: 210, y: 50 },
      data: {
        icon: "app",
        title: "Orbit API",
        subtitle: "Python / FastAPI",
        active: online,
      },
    },
    {
      id: "proxy",
      type: "service",
      position: { x: 420, y: 50 },
      data: {
        icon: "proxy",
        title: "Fault proxy",
        subtitle: fault ? "Traffic stalled" : "Controlled TCP bridge",
        active: online,
        fault,
      },
    },
    {
      id: "db",
      type: "service",
      position: { x: 630, y: 50 },
      data: {
        icon: "database",
        title: "PostgreSQL",
        subtitle: "Isolated database",
        active: online,
      },
    },
  ];
  const edges = [
    ["client", "app"],
    ["app", "proxy"],
    ["proxy", "db"],
  ].map(([source, target], i) => ({
    id: String(i),
    source,
    target,
    animated: online,
    style: { stroke: fault && i > 0 ? "#f3b86b" : "#67754e", strokeWidth: 1.5 },
  }));
  return (
    <div className="flow">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        minZoom={0.2}
        fitView
        fitViewOptions={{ padding: 0.12 }}
        nodesDraggable={false}
        nodesConnectable={false}
        zoomOnScroll={false}
        panOnDrag={false}
        proOptions={{ hideAttribution: false }}
      >
        <Background color="#383b32" gap={18} size={1} />
      </ReactFlow>
      <span className="network-label">
        <LockKeyhole size={11} /> chaos-lab / internal network
      </span>
    </div>
  );
}
function Panel({
  title,
  kicker,
  children,
  action,
  className = "",
}: {
  title: string;
  kicker?: string;
  children: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <section className={`panel ${className}`}>
      <div className="panel-heading">
        <div>
          {kicker && <span className="eyebrow">{kicker}</span>}
          <h2>{title}</h2>
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}
function Chart({ run }: { run: Run | null }) {
  const phases = [
    { key: "baseline", color: "#b9ef76", label: "Baseline" },
    { key: "faulted", color: "#f3b86b", label: "Fault injected" },
    { key: "patched", color: "#a7b5fa", label: "Patched" },
  ];
  const all = phases.flatMap((p) => run?.metrics[p.key] || []);
  const max = Math.max(1400, ...all.map((s) => s.latency_ms));
  return (
    <>
      <div className="chart">
        <div className="chart-labels">
          {[max, max * 0.66, max * 0.33, 0].map((n, i) => (
            <span key={i}>
              {Math.round(n)}
              <small> ms</small>
            </span>
          ))}
        </div>
        <div className="plot">
          <div className="chart-grid" />
          <svg
            viewBox="0 0 600 140"
            preserveAspectRatio="none"
            role="img"
            aria-label="Measured request latency by experiment phase"
          >
            {phases.map((p) => {
              const samples = run?.metrics[p.key] || [];
              return (
                <g key={p.key}>
                  <polyline
                    points={samples
                      .map(
                        (s, i) =>
                          `${(i * 580) / Math.max(1, samples.length - 1) + 10},${135 - (s.latency_ms / max) * 125}`,
                      )
                      .join(" ")}
                    fill="none"
                    stroke={p.color}
                    strokeWidth="2"
                    vectorEffect="non-scaling-stroke"
                  />
                  {samples.map((s, i) => (
                    <circle
                      key={i}
                      cx={(i * 580) / Math.max(1, samples.length - 1) + 10}
                      cy={135 - (s.latency_ms / max) * 125}
                      r="3"
                      fill={p.color}
                    />
                  ))}
                </g>
              );
            })}
          </svg>
          {!all.length && (
            <div className="chart-empty">
              <AudioLines size={24} />
              <span>Your evidence starts here</span>
              <small>
                Run an investigation to capture real request latency.
              </small>
            </div>
          )}
          <div className="x-axis">
            <span>Request 01</span>
            <span>Equivalent fault conditions</span>
            <span>Request 05</span>
          </div>
        </div>
      </div>
      <div className="chart-legend">
        {phases.map((p) => (
          <span key={p.key}>
            <i style={{ background: p.color }} />
            {p.label}
          </span>
        ))}
        <span className="legend-note">Raw samples · no smoothing</span>
      </div>
    </>
  );
}
export default function App() {
  const [view, setView] = useState("Overview");
  const [runs, setRuns] = useState<Run[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [status, setStatus] = useState<Status | null>(null);
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [review, setReview] = useState<Run | null>(null);
  const [tab, setTab] = useState("Activity");
  const [clock, setClock] = useState(new Date());
  const run = runs.find((r) => r.id === selected) || runs[0] || null;
  const online = connected && status?.lab.status === "ok";
  const active =
    !!status?.active_run ||
    !!(
      run &&
      !terminal.includes(run.state) &&
      run.state !== "awaiting_approval"
    );
  async function refresh() {
    try {
      const [nextRuns, nextStatus] = await Promise.all([
        api("/runs"),
        api("/status"),
      ]);
      setRuns(nextRuns);
      setStatus(nextStatus);
      setConnected(true);
    } catch {
      setConnected(false);
    }
  }
  useEffect(() => {
    void refresh();
    const timer = setInterval(() => {
      void refresh();
      setClock(new Date());
    }, 1500);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => {
    if (!review) return;
    const close = (e: KeyboardEvent) => {
      if (e.key === "Escape") setReview(null);
      if (e.key === "Tab") {
        const items = Array.from(
          document.querySelectorAll<HTMLButtonElement>(
            "[role=dialog] button:not(:disabled)",
          ),
        );
        const first = items[0],
          last = items[items.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last?.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first?.focus();
        }
      }
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [review]);
  async function create() {
    setBusy(true);
    setError("");
    try {
      const next = await api("/runs", {});
      setSelected(next.id);
      setReview(next);
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function approve() {
    if (!review) return;
    setBusy(true);
    try {
      await api(`/runs/${review.id}/approve`, { approved: true });
      setReview(null);
      setView("Overview");
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function stop() {
    setBusy(true);
    try {
      await api("/stop", {});
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const nav = [
    { label: "Overview", icon: LayoutDashboard },
    { label: "Investigations", icon: FlaskConical },
    { label: "Evidence", icon: Layers },
    { label: "Configuration", icon: Settings2 },
  ];
  const count = runs.filter((r) => r.verified).length;
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a href="#" className="brand" onClick={() => setView("Overview")}>
          <span className="brand-mark">
            <Zap size={22} fill="currentColor" />
          </span>
          CHAOS<span className="brand-period">.</span>
        </a>
        <div className="workspace">
          <span className="workspace-icon">O</span>
          <div>
            <strong>Orbit workspace</strong>
            <small>Personal / local</small>
          </div>
          <ChevronDown size={14} />
        </div>
        <span className="nav-label">WORKSPACE</span>
        <nav>
          {nav.map(({ label, icon: Icon }) => (
            <button
              key={label}
              className={view === label ? "nav-item selected" : "nav-item"}
              onClick={() => setView(label)}
            >
              <Icon size={17} />
              {label}
              {label === "Investigations" && (
                <span className="nav-count">{runs.length}</span>
              )}
            </button>
          ))}
        </nav>
        <div className="sidebar-project">
          <span className="nav-label">CONNECTED APPLICATION</span>
          <div>
            <span className="project-glyph">
              <Box size={16} />
            </span>
            <span>
              orbit-store<small>Trusted demo fixture</small>
            </span>
            <i className={online ? "green-dot" : "gray-dot"} />
          </div>
        </div>
        <div className="sidebar-bottom">
          <div className="isolation-note">
            <ShieldCheck size={19} />
            <strong>
              A little chaos.
              <br />A lot more confidence.
            </strong>
            <p>
              Isolated by design.
              <br />
              Verified with evidence.
            </p>
            <span>
              LOCAL EXECUTION ONLY <ArrowUpRight size={12} />
            </span>
          </div>
          <a
            className="github-link"
            href="https://reactbits.dev/"
            target="_blank"
            rel="noreferrer"
          >
            <Code2 size={15} />
            Built with React Bits
            <ExternalLink size={12} />
          </a>
          <div className="user">
            <span>DE</span>
            <div>
              Developer environment
              <small>
                <i className={connected ? "green-dot" : "gray-dot"} />
                {connected
                  ? "Control plane connected"
                  : "Control plane offline"}
              </small>
            </div>
          </div>
        </div>
      </aside>
      <main>
        <header className="topbar">
          <div className="breadcrumbs">
            Workspace
            <ChevronRight size={13} />
            <span>{view}</span>
          </div>
          <div className="top-actions">
            <span className="local-badge">
              <span /> LOCAL SANDBOX
            </span>
            <span className="divider" />
            <button
              className="icon-button"
              aria-label="Open configuration"
              onClick={() => setView("Configuration")}
            >
              <Settings2 size={17} />
            </button>
            <span className="avatar">DE</span>
          </div>
        </header>
        <div className="page">
          <div className="page-title">
            <div>
              <span className="eyebrow">
                <span className="tiny-cross">+</span> RELIABILITY CONTROL ROOM
              </span>
              <h1>{view === "Overview" ? "Overview" : view}</h1>
              <p>
                {view === "Overview"
                  ? "Know where your application breaks. And prove it gets better."
                  : view === "Investigations"
                    ? "Every hypothesis, every experiment, every outcome."
                    : view === "Evidence"
                      ? "Trace every conclusion back to an observation."
                      : "A deliberately small blast radius."}
              </p>
            </div>
            <button
              className="primary"
              onClick={create}
              disabled={busy || active || !connected}
            >
              <Plus size={17} />
              {busy ? "Preparing…" : "New investigation"}
              <span className="keycap">↵</span>
            </button>
          </div>
          {!connected && (
            <div className="notice">
              <Radio size={16} />
              <span>
                Control plane is offline. Start it with <code>make api</code> to
                run real investigations.
              </span>
              <button onClick={refresh}>Reconnect</button>
            </div>
          )}
          {error && (
            <div className="notice error" role="alert">
              {error}
              <button onClick={() => setError("")} aria-label="Dismiss error">
                <X size={15} />
              </button>
            </div>
          )}
          {view === "Overview" && (
            <>
              <section className="hero">
                <div className="hero-content">
                  <span className="hero-kicker">
                    <i className="green-dot" />
                    <DecryptedText
                      text="ENGINEER FOR THE UNEXPECTED"
                      animateOn="view"
                      sequential
                      speed={25}
                    />
                  </span>
                  <h2>
                    Find the fault.
                    <br />
                    <span>Prove the fix.</span>
                  </h2>
                  <p>
                    From a fragile dependency to a verified patch.
                    <br />
                    Your reliability investigation, end to end.
                  </p>
                  <button
                    className="text-button"
                    onClick={create}
                    disabled={!connected || busy || active}
                  >
                    Launch an investigation <ArrowUpRight size={16} />
                  </button>
                </div>
                <div className="orbit-art" aria-hidden="true">
                  <div className="orbit-ring ring-one" />
                  <div className="orbit-ring ring-two" />
                  <div className="orbit-ring ring-three" />
                  <div className="orbit-axis" />
                  <div className="orbit-core">
                    <Zap size={43} strokeWidth={1.25} />
                  </div>
                  <span className="orbit-chip chip-one">
                    <Database size={14} /> dependency
                  </span>
                  <span className="orbit-chip chip-two">
                    <CheckCheck size={14} /> resilience
                  </span>
                  <div className="orbit-star star-one" />
                  <div className="orbit-star star-two" />
                  <span className="orbit-caption">
                    CONTROLLED FAILURE. MEASURABLE PROGRESS.
                  </span>
                </div>
                <span className="hero-index">001 / BREAK → LEARN → VERIFY</span>
              </section>
              <div className="stat-grid">
                {[
                  {
                    label: "Investigations",
                    value: String(runs.length).padStart(2, "0"),
                    note: "Recorded in this workspace",
                    icon: FlaskConical,
                    extra: "ALL TIME",
                  },
                  {
                    label: "Verified fixes",
                    value: String(count).padStart(2, "0"),
                    note: count
                      ? "Acceptance criteria passed"
                      : "Evidence before confidence",
                    icon: ShieldCheck,
                    extra: "MEASURED",
                  },
                  {
                    label: "Fault response",
                    value: run?.summary.patched
                      ? Math.round(run.summary.patched.p95_ms) + ""
                      : "—",
                    unit: run?.summary.patched ? "ms" : "",
                    note: "Patched response latency · p95",
                    icon: Activity,
                    extra: "LATEST RUN",
                  },
                  {
                    label: "Environment",
                    value: online ? "Isolated" : "Offline",
                    note: online
                      ? "Docker · internal lab network"
                      : "Start the lab with make lab",
                    icon: Box,
                    extra: "LOCAL ONLY",
                  },
                ].map((s, i) => (
                  <SpotlightCard
                    key={s.label}
                    className="stat-card"
                    spotlightColor="rgba(190, 244, 119, 0.13)"
                  >
                    <div className="stat-top">
                      <span>{s.label}</span>
                      <s.icon size={16} />
                    </div>
                    <div
                      className={`stat-value ${i === 3 ? "environment-value" : ""}`}
                    >
                      {i === 3 && (
                        <i className={online ? "green-dot" : "gray-dot"} />
                      )}
                      {s.value}
                      <small>{s.unit}</small>
                    </div>
                    <div className="stat-bottom">
                      <span>{s.note}</span>
                    </div>
                  </SpotlightCard>
                ))}
              </div>
              <div className="main-grid">
                <Panel
                  title="Application topology"
                  kicker="01 / THE SYSTEM"
                  action={
                    <span className="subtle-tag">
                      <GitBranch size={12} /> orbit-store
                    </span>
                  }
                >
                  <Architecture
                    online={!!online}
                    fault={!!status?.lab.fault_active}
                  />
                  <div className="panel-foot">
                    <span>
                      <i className={online ? "green-dot" : "gray-dot"} />
                      {online ? "Lab reachable" : "Awaiting lab connection"}
                    </span>
                    <span>
                      1 application <b>·</b> 1 dependency <b>·</b> 1 fault
                      boundary
                    </span>
                  </div>
                </Panel>
                <Panel
                  title="Investigation pipeline"
                  kicker="02 / THE PROCESS"
                  action={
                    <span
                      className={`status-pill ${run?.verified ? "lime" : ""}`}
                    >
                      {run ? formatState(run.state) : "Ready to explore"}
                    </span>
                  }
                >
                  <div className="pipeline">
                    {[
                      {
                        title: "Understand the system",
                        note: "Inspect routes & dependencies",
                        icon: Network,
                      },
                      {
                        title: "Introduce a controlled failure",
                        note: "Measure behavior under stress",
                        icon: Zap,
                      },
                      {
                        title: "Diagnose & propose a patch",
                        note: "Connect evidence to a root cause",
                        icon: Code2,
                      },
                      {
                        title: "Replay. Compare. Verify.",
                        note: "Same fault, measurable improvement",
                        icon: ShieldCheck,
                      },
                    ].map((item, i) => {
                      const step = run ? stages.indexOf(run.state) : -1;
                      const done =
                        run?.verified ||
                        (i === 0 && step >= 0) ||
                        (i === 1 && step >= 2) ||
                        (i === 2 && step >= 4);
                      const current =
                        run &&
                        !terminal.includes(run.state) &&
                        ((i === 1 && step < 2 && step >= 0) ||
                          (i === 2 && step >= 2 && step < 4) ||
                          (i === 3 && step >= 4));
                      return (
                        <div
                          className={`pipeline-step ${done ? "complete" : ""} ${current ? "current" : ""}`}
                          key={item.title}
                        >
                          <span className="step-icon">
                            {done ? (
                              <Check size={16} />
                            ) : current ? (
                              <Loader2 size={16} className="spin" />
                            ) : (
                              <item.icon size={16} />
                            )}
                          </span>
                          <div>
                            <strong>{item.title}</strong>
                            <small>{item.note}</small>
                          </div>
                          <span className="step-number">0{i + 1}</span>
                        </div>
                      );
                    })}
                  </div>
                  <div className="pipeline-bottom">
                    <ShieldCheck size={14} />
                    Human approval. Automatic cleanup.
                  </div>
                </Panel>
              </div>
              <div className="lower-grid">
                <Panel
                  title="The impact, in milliseconds"
                  kicker="03 / THE EVIDENCE"
                  action={
                    <span className="subtle-tag">
                      Response latency <ChevronDown size={12} />
                    </span>
                  }
                >
                  <Chart run={run} />
                </Panel>
                <Panel
                  title="Agent activity"
                  kicker="04 / THE INVESTIGATION"
                  className="activity-panel"
                  action={
                    <span className="live-label">
                      <i className={active ? "green-dot" : "gray-dot"} />
                      {active ? "LIVE" : "STANDBY"}
                    </span>
                  }
                >
                  <div className="terminal-tabs">
                    {["Activity", "Diagnosis", "Patch"].map((t) => (
                      <button
                        className={tab === t ? "active" : ""}
                        key={t}
                        onClick={() => setTab(t)}
                      >
                        {t}
                      </button>
                    ))}
                    <Terminal size={13} />
                  </div>
                  <div className="terminal-body" aria-live="polite">
                    {tab === "Activity" ? (
                      run?.events.length ? (
                        run.events.map((event, i) => (
                          <div className="log-line" key={i}>
                            <time>
                              {new Date(event.time).toLocaleTimeString("en-GB")}
                            </time>
                            <span
                              className={
                                event.state === "verified" ? "lime-text" : ""
                              }
                            >
                              <b>{event.state === "verified" ? "✓" : "›"}</b>
                              {event.message}
                            </span>
                          </div>
                        ))
                      ) : (
                        <div className="terminal-empty">
                          <span className="terminal-prompt">
                            ❯ <span className="cursor" />
                          </span>
                          <p>Ready when you are.</p>
                          <small>
                            Create an investigation to start collecting
                            evidence.
                          </small>
                        </div>
                      )
                    ) : tab === "Diagnosis" ? (
                      run?.diagnosis ? (
                        <div className="diagnosis">
                          <span className="subtle-tag">
                            {run.mode === "llm"
                              ? "LLM-assisted diagnosis"
                              : "Deterministic analysis"}
                          </span>
                          <p>{run.diagnosis.cause}</p>
                          <small>{run.diagnosis.uncertainty}</small>
                        </div>
                      ) : (
                        <div className="terminal-empty">
                          <Code2 size={22} />
                          <p>Evidence comes first.</p>
                          <small>
                            A diagnosis appears after the failure is observed.
                          </small>
                        </div>
                      )
                    ) : (
                      <pre className="diff">
                        {run?.patch ||
                          "// A candidate patch appears after diagnosis.\n// Your original source remains untouched."}
                      </pre>
                    )}
                  </div>
                  <div className="terminal-footer">
                    <span>
                      <CircleDot size={12} />
                      {run
                        ? run.mode === "llm"
                          ? "LLM reasoning"
                          : "Deterministic reasoning"
                        : "Waiting for investigation"}
                    </span>
                    {run && (
                      <a href={`/api/runs/${run.id}/report`} download>
                        Export <ArrowDownToLine size={12} />
                      </a>
                    )}
                  </div>
                </Panel>
              </div>
              {run?.state === "awaiting_approval" && (
                <div className="approval-strip">
                  <ShieldCheck size={20} />
                  <div>
                    <strong>Your experiment is ready for review.</strong>
                    <span>No faults will be injected until you approve.</span>
                  </div>
                  <button className="secondary" onClick={() => setReview(run)}>
                    Review experiment <ArrowRight size={15} />
                  </button>
                </div>
              )}
              {run?.verified && (
                <div className="approval-strip success">
                  <CheckCheck size={23} />
                  <div>
                    <strong>Resilience, backed by evidence.</strong>
                    <span>
                      All faulted requests returned a bounded 503. Healthy
                      behavior and recovery passed.
                    </span>
                  </div>
                  <a
                    className="secondary"
                    href={`/api/runs/${run.id}/report`}
                    download
                  >
                    Download report <ArrowDownToLine size={15} />
                  </a>
                </div>
              )}
            </>
          )}
          {view === "Investigations" && (
            <Panel
              title="Investigation history"
              action={
                <span className="subtle-tag">{runs.length} recorded</span>
              }
            >
              <div className="history-table">
                <div className="history-row history-head">
                  <span>INVESTIGATION</span>
                  <span>CREATED</span>
                  <span>RESULT</span>
                  <span>MODE</span>
                  <span />
                </div>
                {runs.map((r) => (
                  <button
                    className="history-row"
                    key={r.id}
                    onClick={() => {
                      setSelected(r.id);
                      setView("Overview");
                    }}
                  >
                    <span>
                      <FlaskConical size={16} />
                      <strong>
                        Database connection stall<small>{r.id}</small>
                      </strong>
                    </span>
                    <span>{new Date(r.created_at).toLocaleString()}</span>
                    <span className={r.verified ? "lime-text" : ""}>
                      {formatState(r.state)}
                    </span>
                    <span>{r.mode}</span>
                    <ArrowUpRight size={16} />
                  </button>
                ))}
              </div>
              {!runs.length && (
                <div className="empty-state">
                  <FlaskConical size={36} />
                  <h3>No investigations yet</h3>
                  <p>
                    One controlled failure is the beginning of a more reliable
                    system.
                  </p>
                  <button
                    className="primary"
                    onClick={create}
                    disabled={!connected}
                  >
                    Create your first investigation <Plus size={16} />
                  </button>
                </div>
              )}
            </Panel>
          )}
          {view === "Evidence" && (
            <>
              <div className="evidence-toolbar">
                <span>Investigation</span>
                <select
                  aria-label="Select investigation"
                  value={run?.id || ""}
                  onChange={(e) => setSelected(e.target.value)}
                >
                  {!runs.length && <option>No investigations</option>}
                  {runs.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.id} · {formatState(r.state)}
                    </option>
                  ))}
                </select>
                {run && (
                  <a
                    className="secondary"
                    href={`/api/runs/${run.id}/report`}
                    download
                  >
                    Full report <ArrowDownToLine size={15} />
                  </a>
                )}
              </div>
              <div className="evidence-grid">
                {[
                  "baseline",
                  "faulted",
                  "patched_baseline",
                  "patched",
                  "recovery",
                ].map((phase) => (
                  <Panel
                    key={phase}
                    title={formatState(phase)}
                    action={<Activity size={16} />}
                  >
                    <div className="evidence-metric">
                      {run?.summary[phase]
                        ? Math.round(run.summary[phase].p95_ms)
                        : "—"}
                      <small> ms p95</small>
                    </div>
                    <p className="evidence-description">
                      {run?.summary[phase]
                        ? `${run.summary[phase].requests} requests · ${run.summary[phase].success_rate}% HTTP 200 · ${run.summary[phase].timeouts} timeouts`
                        : "No observations recorded."}
                    </p>
                    {run?.metrics[phase] && (
                      <a
                        className="artifact-link"
                        href={`/api/runs/${run.id}/artifacts/${phase}.json`}
                        download
                      >
                        Download raw samples <ArrowDownToLine size={14} />
                      </a>
                    )}
                  </Panel>
                ))}
              </div>
              {run?.diagnosis && (
                <Panel title="Evidence-backed diagnosis">
                  <div className="report-content">
                    <a
                      className="artifact-link"
                      href={`/api/runs/${run!.id}/artifacts/report.md`}
                      download
                    >
                      Readable report <ArrowDownToLine size={14} />
                    </a>
                    <p>{run.diagnosis.cause}</p>
                    <ul>
                      {run.diagnosis.evidence.map((e) => (
                        <li key={e}>{e}</li>
                      ))}
                    </ul>
                    <p className="muted">{run.diagnosis.uncertainty}</p>
                    <a
                      className="artifact-link"
                      href={`/api/runs/${run.id}/artifacts/tests.txt`}
                      download
                    >
                      Candidate test output <ArrowDownToLine size={14} />
                    </a>
                    <a
                      className="artifact-link"
                      href={`/api/runs/${run.id}/artifacts/containers.log`}
                      download
                    >
                      Container logs <ArrowDownToLine size={14} />
                    </a>
                  </div>
                </Panel>
              )}
            </>
          )}
          {view === "Configuration" && (
            <div className="config-grid">
              <Panel title="Execution boundary" kicker="SAFETY BY DESIGN">
                <div className="config-list">
                  {[
                    ["Target allowlist", "orbit-store only"],
                    ["Fault type", "PostgreSQL TCP stall"],
                    ["Maximum fault window", "20 seconds (independent expiry)"],
                    ["Investigation deadline", "120 seconds"],
                    ["Container limits", "0.5 CPU / 256 MB / 100 processes"],
                    ["Network", "Internal Docker Compose network"],
                    ["Approval policy", "Required before every experiment"],
                    ["Patch destination", "Disposable working copy only"],
                  ].map(([a, b]) => (
                    <div key={a}>
                      <span>{a}</span>
                      <strong>{b}</strong>
                    </div>
                  ))}
                </div>
              </Panel>
              <Panel title="Local setup" kicker="GET THE LAB RUNNING">
                <div className="setup-content">
                  <p>Run these commands from the project root.</p>
                  <pre>
                    make setup{"\n"}make lab{"\n"}make api{"\n"}
                    <span># in another terminal</span>
                    {"\n"}make web
                  </pre>
                  <h3>Reasoning provider</h3>
                  <p>
                    Deterministic analysis is available without credentials. Set{" "}
                    <code>CHAOS_LLM_URL</code>, <code>CHAOS_LLM_MODEL</code>,
                    and <code>CHAOS_LLM_API_KEY</code> in the backend
                    environment to enable the structured LLM adapter.
                  </p>
                  <div className="config-note">
                    <ShieldCheck size={18} />
                    <span>
                      This version supports the trusted demo fixture. Arbitrary
                      repositories and production targets are outside its
                      execution boundary.
                    </span>
                  </div>
                </div>
              </Panel>
            </div>
          )}
          <footer className="page-footer">
            <span>
              <span className="footer-mark">✳</span> CHAOS AGENT <b>/</b> BREAK
              WITH INTENTION.
            </span>
            <span>
              Local-first. Evidence-driven.
              <i /> {clock.toLocaleTimeString("en-GB")}{" "}
              <span className="muted">LOCAL</span>
            </span>
          </footer>
        </div>
      </main>
      {active && (
        <button className="stop-button" onClick={stop} disabled={busy}>
          <Square size={13} fill="currentColor" />
          Emergency stop
        </button>
      )}
      {review && (
        <div
          className="modal-backdrop"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) setReview(null);
          }}
        >
          <section
            className="review-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="review-title"
          >
            <button
              className="modal-close icon-button"
              onClick={() => setReview(null)}
              aria-label="Close review"
              autoFocus
            >
              <X size={20} />
            </button>
            <span className="modal-icon">
              <ShieldCheck size={25} />
            </span>
            <span className="eyebrow">HUMAN IN THE LOOP</span>
            <h2 id="review-title">A small, intentional failure.</h2>
            <p>
              Review the experiment before the agent touches your local lab.
            </p>
            <div className="review-spec">
              <div>
                <span>Target</span>
                <strong>orbit-store / PostgreSQL</strong>
              </div>
              <div>
                <span>Fault</span>
                <strong>Stall traffic through the TCP proxy</strong>
              </div>
              <div>
                <span>Blast radius</span>
                <strong>Internal demo network only</strong>
              </div>
              <div>
                <span>Fault window</span>
                <strong>
                  {review.spec.duration_seconds}s · automatically expires
                </strong>
              </div>
              <div>
                <span>Patch policy</span>
                <strong>Disposable copy · original untouched</strong>
              </div>
            </div>
            <h3>Hypothesis</h3>
            <p>{review.spec.hypothesis}</p>
            <h3>What counts as verified?</h3>
            <p>{review.spec.acceptance}</p>
            {!online && (
              <div className="notice">
                The lab is offline. Run <code>make lab</code> first.
              </div>
            )}
            <div className="modal-actions">
              <button className="secondary" onClick={() => setReview(null)}>
                Keep as draft
              </button>
              <button
                className="primary"
                disabled={busy || !online || active}
                onClick={approve}
              >
                <Play size={15} />
                {busy ? "Starting…" : "Approve & run experiment"}
              </button>
            </div>
            <small className="modal-footnote">
              <LockKeyhole size={12} />
              Approval covers this fixed experiment and its isolated
              verification replay.
            </small>
          </section>
        </div>
      )}
    </div>
  );
}
