import { useEffect, useMemo, useRef, useState } from "react";
import {
  ReactFlow,
  ReactFlowProvider,
  Background,
  Controls,
  MiniMap,
  Handle,
  Position,
  useReactFlow,
  applyNodeChanges,
} from "@xyflow/react";
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  CircleHelp,
  Database,
  Download,
  FileJson,
  GitCompareArrows,
  Link2,
  Play,
  RefreshCw,
  Shield,
  Square,
  Upload,
  Waypoints,
  X,
  Activity,
} from "lucide-react";
import "./connected.css";

async function api(path: string, body?: unknown) {
  const response = await fetch(
    "/api/connected" + path,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
  );
  const value = await response.json();
  if (!response.ok)
    throw Error(
      typeof value.detail === "string"
        ? value.detail
        : JSON.stringify(value.detail),
    );
  return value;
}
function download(value: unknown, name: string) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(value, null, 2)], { type: "application/json" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}
const date = (value: any) =>
  value
    ? new Date(
        typeof value === "number" ? value * 1000 : value,
      ).toLocaleTimeString()
    : "Never";

function ObservedNode({ data }: { data: any }) {
  const state = data.observation
    ? data.observation.failed
      ? "failed"
      : data.observation.known
        ? "healthy"
        : "unknown"
    : "unknown";
  return (
    <article
      className={`observed-node ${state} ${data.focused ? "focused" : ""}`}
    >
      <Handle type="target" position={Position.Left} />
      <div className="observed-kind">
        <span>
          {data.provider} / {data.kind}
        </span>
        <b>
          {state === "unknown"
            ? "NOT OBSERVED"
            : state === "failed"
              ? "FAILING"
              : "OBSERVED OK"}
        </b>
      </div>
      <h3>{data.name}</h3>
      <code>{data.id}</code>
      <div className="observed-location">
        {data.region || "Region unreported"} ·{" "}
        {data.zones?.join(", ") || "Zone unreported"}
      </div>
      <div className="observed-metrics">
        {data.observation ? (
          <>
            <span>
              <b>{data.observation.calls}</b> recorded calls
            </span>
            <span>
              <b>{data.observation.elapsed.toFixed(1)}</b> ms max
            </span>
          </>
        ) : (
          <p>
            Connect telemetry or run an instrumented workload to measure this
            service.
          </p>
        )}
      </div>
      <footer>
        <span>{data.source}</span>
        <small>{data.revision || "Revision unreported"}</small>
      </footer>
      <Handle type="source" position={Position.Right} />
      {data.focused && data.story && (
        <aside
          className="observed-story nodrag nopan"
          aria-label={`Measured story for ${data.name}`}
        >
          <span className="observed-kicker">
            RECORDED EVIDENCE · {data.story.phase}
          </span>
          <h3>{data.story.title}</h3>
          <p>{data.story.message}</p>
          {data.story.detail && <code>{data.story.detail}</code>}
          <small>
            {data.story.timestamp && date(data.story.timestamp)} ·{" "}
            {data.story.source}
          </small>
          <button onClick={data.next} disabled={data.last}>
            Next observation <ArrowRight size={14} />
          </button>
        </aside>
      )}
    </article>
  );
}
const types = { observed: ObservedNode };

function Workspace({ onExit }: { onExit: () => void }) {
  const flow = useReactFlow();
  const [liveTelemetry, setLiveTelemetry] = useState(false);
  const [ideas, setIdeas] = useState<any[]>([]);
  const [signals, setSignals] = useState<any>(null);
  const [explanation, setExplanation] = useState<any>(null);
  const [reviewId, setReviewId] = useState("");
  const [telemetryStatus, setTelemetryStatus] = useState("Not connected");
  const [viewportWidth, setViewportWidth] = useState(window.innerWidth);
  useEffect(() => {
    const resized = () => setViewportWidth(window.innerWidth);
    window.addEventListener("resize", resized);
    return () => window.removeEventListener("resize", resized);
  }, []);
  const [envs, setEnvs] = useState<any[]>([]),
    [env, setEnv] = useState<any>(null),
    [runs, setRuns] = useState<any[]>([]),
    [run, setRun] = useState<any>(null);
  const [nodes, setNodes] = useState<any[]>([]),
    [selected, setSelected] = useState(""),
    [phase, setPhase] = useState("fault"),
    [storyIndex, setStoryIndex] = useState(0),
    [follow, setFollow] = useState(true);
  const [plan, setPlan] = useState<any>(null),
    [review, setReview] = useState<any>(null),
    [confirmation, setConfirmation] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [panel, setPanel] = useState<
    "experiment" | "evidence" | "improve" | "connect"
  >("connect");
  const [message, setMessage] = useState(""),
    [chat, setChat] = useState<any[]>([]),
    [llm, setLlm] = useState(false),
    [question, setQuestion] = useState("");
  const [raw, setRaw] = useState(""),
    [jsonError, setJsonError] = useState(""),
    [assertionRaw, setAssertionRaw] = useState("[]"),
    [assertionError, setAssertionError] = useState(""),
    [comparison, setComparison] = useState<any>(null),
    [before, setBefore] = useState(""),
    [traces, setTraces] = useState<any[]>([]),
    [traceBatch, setTraceBatch] = useState<any>(null);
  const [format, setFormat] = useState("manifest"),
    [inventoryPreview, setInventoryPreview] = useState<any>(null),
    [newName, setNewName] = useState("Imported staging system"),
    [audit, setAudit] = useState<any[]>([]);
  const file = useRef<HTMLInputElement>(null),
    traceFile = useRef<HTMLInputElement>(null),
    epoch = useRef(0);
  useEffect(() => {
    api("/environments")
      .then(setEnvs)
      .catch((e) => setError(e.message));
    api("/capabilities")
      .then((v) => setLlm(v.llm_available))
      .catch((e) => setError(e.message));
  }, []);
  async function loadEnvironment(id: string) {
    if (!id) return;
    const version = ++epoch.current;
    setError("");
    setRun(null);
    setExplanation(null);
    setReview(null);
    setComparison(null);
    setChat([]);
    setIdeas([]);
    setTraces([]);
    setTraceBatch(null);
    setLiveTelemetry(false);
    setAudit([]);
    setRaw("");
    try {
      const value = await api("/environments/" + id);
      if (version !== epoch.current) return;
      setEnv(value);
      setSelected(id);
      const loadedRuns = await api("/runs?environment_id=" + id);
      if (version !== epoch.current) return;
      setRuns(loadedRuns);
      setPanel(value.workloads.length ? "experiment" : "connect");
      setNodes(
        value.inventory.resources.map((r: any, i: number) => ({
          id: r.id,
          type: "observed",
          position: { x: (i % 3) * 450, y: Math.floor(i / 3) * 400 },
          data: r,
        })),
      );
      const cap = value.capabilities[0],
        work = value.workloads[0];
      if (cap && work) {
        const rule = {
          resource: cap.resources[0] || null,
          operation: cap.operations[0] || "*",
          caller: null,
          after_calls: 0,
          every_n: 1,
          actions: [
            {
              type: "error",
              code: cap.protocols[0] === "sql" ? "42P01" : "503",
              message:
                cap.protocols[0] === "sql"
                  ? "relation does not exist"
                  : "Dependency unavailable",
              delay_ms: 0,
            },
          ],
        };
        const p = {
          environment_id: id,
          title: "Dependency resilience check",
          workload: work.id,
          target: cap.target,
          adapter: cap.adapter,
          template: cap.template,
          program:
            cap.adapter === "application-hook"
              ? {
                  title: "Selected call response",
                  protocol: cap.protocols[0] || "http",
                  rules: [rule],
                  traffic: [],
                }
              : null,
          requests_per_phase: 3,
          interval_ms: 100,
          request_timeout_ms: 4000,
          fault_ttl_seconds: 30,
          expected_status: 200,
          max_latency_ms: 2000,
          assertions: [],
          stop_after_failures: 5,
          baseline_required: true,
        };
        setPlan(p);
        setRaw(JSON.stringify(p.program, null, 2));
      } else setPlan(null);
      setTimeout(() => flow.fitView({ padding: 0.3, duration: 400 }), 100);
    } catch (e) {
      setError((e as Error).message);
    }
  }
  useEffect(() => {
    if (!selected) return;
    let cancelled = false;
    const timer = setInterval(() => {
      api("/environments/" + selected)
        .then((value) =>
          setEnv((old: any) => (old?.id === value.id ? value : old)),
        )
        .catch(() => {});
      api("/runs?environment_id=" + selected)
        .then((values) => {
          if (!cancelled) setRuns(values);
        })
        .catch(() => {});
    }, 2500);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [selected]);
  useEffect(() => {
    if (!liveTelemetry || !selected) return;
    let stopped = false;
    const refresh = async () => {
      try {
        const [value, signalData] = await Promise.all([
          api("/environments/" + selected + "/telemetry"),
          api("/environments/" + selected + "/signals"),
        ]);
        if (stopped) return;
        setSignals(signalData);
        setTelemetryStatus(
          value.fresh
            ? "Receiving recent spans"
            : "No recent spans · health unknown",
        );
        setTraceBatch({ ...value, live: true });
        setRun(null);
      } catch (e) {
        if (!stopped) {
          setTelemetryStatus((e as Error).message);
          setTraceBatch(null);
        }
      }
    };
    void refresh();
    const timer = setInterval(refresh, 3000);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [liveTelemetry, selected]);
  useEffect(() => {
    if (!run || !["queued", "running", "stop-requested"].includes(run.status))
      return;
    let cancelled = false;
    const timer = setInterval(
      () =>
        api("/runs/" + run.id)
          .then((value) => {
            if (!cancelled) setRun(value);
          })
          .catch((e) => setError(e.message)),
      700,
    );
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [run?.id, run?.status]);
  useEffect(() => {
    setAssertionRaw(JSON.stringify(plan?.assertions || [], null, 2));
    setAssertionError("");
  }, [JSON.stringify(plan?.assertions), selected]);
  function edit(p: any) {
    setPlan(p);
    setReview(null);
    setConfirmation("");
  }
  async function act(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const observations = useMemo<any[]>(() => {
    if (traceBatch)
      return traceBatch.spans
        .filter((s: any) => s.service)
        .map((s: any) => ({
          service: s.service,
          phase: traceBatch.live ? "live trace" : "imported trace",
          timestamp: new Date(
            Number(BigInt(s.start_ns) / 1000000n),
          ).toISOString(),
          title: s.name,
          message: s.status_known
            ? s.error
              ? "This imported span records an error."
              : "This imported span records success."
            : "This span has no explicit success/error status; health is unknown.",
          detail: `${s.elapsed_ms.toFixed(1)} ms · ${s.operation} ${s.resource}`,
          source: `OTLP · ${s.trace_id.slice(0, 8)} · ${s.revision}`,
          failed: s.error,
          known: s.status_known,
          elapsed: s.elapsed_ms,
        }));
    const ev = run?.evidence || run?.progress?.evidence;
    if (!ev) return [];
    const samples = (
      (run.assessment || run.progress?.assessment)?.samples || []
    )
      .filter((s: any) => s.phase === phase)
      .map((s: any) => ({
        service: s.service,
        phase: s.phase,
        timestamp: s.timestamp,
        title: s.error
          ? "Request did not complete"
          : `HTTP ${s.status} · ${s.elapsed_ms.toFixed(1)} ms`,
        message: s.passed
          ? "This request met every configured acceptance check."
          : s.checks
              .filter((c: any) => !c.passed)
              .map((c: any) => c.name + " failed")
              .join(". "),
        detail: s.checks
          .map((c: any) => (c.passed ? "✓ " : "× ") + c.name)
          .join(" · "),
        source: `Request ${s.trace_id?.slice(0, 8)}`,
        failed: !s.passed,
        elapsed: s.elapsed_ms,
      }));
    const spans = (ev.spans || [])
      .filter((s: any) => s.phase === phase)
      .map((s: any) => ({
        service: s.service,
        phase: s.phase,
        timestamp: s.timestamp,
        title: `${s.operation} ${s.resource}`,
        message:
          s.injected && !s.completed_fault
            ? "The fault lease expired before the requested behavior finished. This call does not establish that the scenario was exercised."
            : s.injected
              ? `The application adapter applied ${s.code || s.outcome} to this call. ${s.outcome === "delayed" ? "The underlying operation then ran." : "This is an injected client response, not a database state change."}`
              : `The instrumented operation ${s.outcome === "success" ? "completed" : s.outcome}.`,
        detail: `${s.elapsed_ms.toFixed(1)} ms · ${s.code || s.outcome}`,
        source: s.source
          ? `${s.source.kind || s.source.file + ":" + s.source.line} · ${s.revision}`
          : "Authenticated connector",
        failed: ["error", "timeout", "operation-error"].includes(s.outcome),
        elapsed: s.elapsed_ms,
      }));
    const steps = (ev.events || [])
      .filter((e: any) => e.step && e.phase === phase)
      .map((e: any) => ({
        service: e.service,
        phase: e.phase,
        timestamp: e.timestamp,
        title: e.message,
        message: `Expected HTTP ${e.expected_status}.`,
        source: `Journey step ${e.step}`,
        failed: e.status !== e.expected_status,
        elapsed: 0,
      }));
    return [...spans, ...steps, ...samples].sort(
      (a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp),
    );
  }, [run, phase, traceBatch]);
  const story =
    observations[Math.min(storyIndex, Math.max(0, observations.length - 1))];
  useEffect(() => setStoryIndex(0), [phase, run?.id]);
  useEffect(() => {
    if (!story || !follow) return;
    const n = nodes.find((n) => n.id === story.service);
    if (!n) return;
    const timer = setTimeout(
      () =>
        flow.setCenter(
          n.position.x + (viewportWidth <= 700 ? 150 : 330),
          n.position.y + (viewportWidth <= 700 ? 340 : 160),
          {
            zoom: viewportWidth <= 700 ? 0.65 : 1,
            duration: 450,
          },
        ),
      150,
    );
    return () => clearTimeout(timer);
  }, [
    story?.service,
    storyIndex,
    follow,
    viewportWidth,
    nodes.length,
    run?.id,
  ]);
  const drawn = nodes.map((n) => {
    const obs = observations.filter((o) => o.service === n.id);
    return {
      ...n,
      zIndex: follow && story?.service === n.id ? 1000 : 0,
      data: {
        ...n.data,
        focused: follow && story?.service === n.id,
        story,
        next: () =>
          setStoryIndex((i) => Math.min(i + 1, observations.length - 1)),
        last: storyIndex >= observations.length - 1,
        observation: obs.length
          ? {
              calls: obs.length,
              failed: obs.some((o: any) => o.failed),
              known: obs.some((o: any) => o.known !== false),
              elapsed: Math.max(...obs.map((o) => o.elapsed)),
            }
          : null,
      },
    };
  });
  const edges = [
    ...(env?.inventory.links || []),
    ...((liveTelemetry && traceBatch?.links) || []).filter(
      (e: any) =>
        !(env?.inventory.links || []).some(
          (v: any) =>
            v.source === e.source && v.target === e.target && v.kind === e.kind,
        ),
    ),
  ].map((e: any, i: number) => ({
    id: "link-" + i,
    source: e.source,
    target: e.target,
    label: `${e.kind} · ${e.provenance}`,
    animated: false,
    style: {
      stroke: e.provenance === "observed" ? "#356fbd" : "#98a7ba",
      strokeDasharray: e.provenance === "observed" ? undefined : "5 4",
    },
    labelStyle: { fontSize: 10 },
  }));
  const online = env?.last_seen && Date.now() / 1000 - env.last_seen < 20;
  return (
    <div className="connected-workspace">
      <header className="connected-header">
        <a className="connected-brand" href="/">
          <Waypoints size={22} />
          faultline
        </a>
        <div className="connected-mode">
          <button onClick={onExit}>Simulate</button>
          <span>Connected system</span>
        </div>
        <select
          aria-label="Connected environment"
          value={selected}
          disabled={busy}
          onChange={(e) => act(() => loadEnvironment(e.target.value))}
        >
          <option value="">Select an environment</option>
          {envs.map((e) => (
            <option key={e.id} value={e.id}>
              {e.inventory.name}
            </option>
          ))}
        </select>
        <button
          aria-label="Refresh environments"
          onClick={() => act(async () => setEnvs(await api("/environments")))}
        >
          <RefreshCw size={16} />
        </button>
        <span className={`connector-state ${online ? "online" : ""}`}>
          {online ? "Connector online" : "No active connector"}
        </span>
        <button
          className="connected-stop"
          disabled={!env}
          onClick={() =>
            act(async () => {
              await api("/environments/" + env.id + "/stop", {});
              setEnv({ ...env, stop_latch: true });
            })
          }
        >
          <Square size={13} /> Stop environment
        </button>
      </header>
      <nav className="connected-tabs">
        {(["experiment", "evidence", "improve", "connect"] as const).map(
          (t) => (
            <button
              className={panel === t ? "active" : ""}
              key={t}
              disabled={busy}
              onClick={() => setPanel(t)}
            >
              {
                {
                  experiment: "Experiment",
                  evidence: "Evidence",
                  improve: "Compare & improve",
                  connect: "Connect & discover",
                }[t]
              }
            </button>
          ),
        )}
        <span>
          {env?.inventory.environment?.toUpperCase() || "NO ENVIRONMENT"} ·{" "}
          {nodes.length} resources ·{" "}
          {traceBatch
            ? "IMPORTED TELEMETRY"
            : run
              ? "RECORDED RUN"
              : "INVENTORY ONLY"}
        </span>
      </nav>
      <main className="connected-layout">
        <section
          className="connected-canvas"
          aria-label="Connected architecture canvas"
        >
          <ReactFlow
            nodes={drawn}
            edges={edges}
            nodeTypes={types}
            onNodesChange={(changes) =>
              setNodes((n) => applyNodeChanges(changes, n))
            }
            fitView
            minZoom={0.2}
            maxZoom={1.5}
            nodesConnectable={false}
          >
            <Background color="#d8e1ec" gap={24} />
            <Controls />
            <MiniMap nodeColor="#b8c8dc" />
          </ReactFlow>
          {!nodes.length && (
            <div className="connected-empty">
              <span className="observed-kicker">YOUR SYSTEM. MEASURED.</span>
              <h1>
                Bring the architecture
                <br />
                that actually runs.
              </h1>
              <p>
                Connect a local staging application or inspect an infrastructure
                export. Unknown services stay unknown until we have evidence.
              </p>
              <button onClick={() => setPanel("connect")}>
                Connect a system <ArrowRight size={16} />
              </button>
            </div>
          )}
          {(run || traceBatch) && (
            <div className="connected-replay">
              <div className="phase-switch">
                {["baseline", "fault", "recovery"].map((p) => (
                  <button
                    key={p}
                    className={phase === p ? "active" : ""}
                    onClick={() => setPhase(p)}
                  >
                    {p}
                  </button>
                ))}
              </div>
              <label>
                <input
                  type="checkbox"
                  checked={follow}
                  onChange={(e) => setFollow(e.target.checked)}
                />{" "}
                Follow evidence
              </label>
              <button
                disabled={storyIndex === 0}
                aria-label="Previous observation"
                onClick={() => setStoryIndex((i) => i - 1)}
              >
                <ArrowLeft size={16} />
              </button>
              <span>
                {observations.length ? storyIndex + 1 : 0} /{" "}
                {observations.length}
              </span>
              <button
                disabled={storyIndex >= observations.length - 1}
                aria-label="Next recorded observation"
                onClick={() => setStoryIndex((i) => i + 1)}
              >
                <ArrowRight size={16} />
              </button>
              <b>
                {traceBatch
                  ? traceBatch.live
                    ? "Live telemetry"
                    : "Imported trace"
                  : run?.status}
              </b>
            </div>
          )}
          <div className="connected-legend">
            <i />
            Unobserved <i className="ok" />
            Observed OK <i className="bad" />
            Acceptance failed{" "}
            <small>No simulated traffic or cost is shown here.</small>
          </div>
        </section>
        <aside className="connected-inspector">
          {error && (
            <div className="connected-error" role="alert">
              {error}
            </div>
          )}
          {env?.stop_latch && (
            <div className="connected-error">
              Emergency stop is engaged.
              <button
                onClick={() =>
                  act(async () => {
                    await api("/environments/" + env.id + "/resume", {});
                    setEnv({ ...env, stop_latch: false });
                  })
                }
              >
                Clear stop latch
              </button>
            </div>
          )}
          {panel === "connect" && (
            <>
              <span className="observed-kicker">CUSTOMER-SIDE EXECUTION</span>
              <h2>Connect your staging system</h2>
              <p>
                The connector runs beside your application. Endpoint credentials
                remain there; this canvas receives inventory and measured
                results.
              </p>
              <div className="connection-guide">
                <b>1 / Start the reference stack</b>
                <code>
                  docker compose -f examples/connected-shop/compose.yaml up -d
                  --build
                </code>
                <b>2 / Configure the local adapter credential</b>
                <code>
                  export FAULTLINE_HOOK_TOKEN=local-staging-hook-token-only
                </code>
                <b>3 / Enroll and run the connector</b>
                <code>
                  PYTHONPATH=backend uv run python -m chaos.connected.connector
                  enroll --config examples/connected-shop/original.json
                  --credentials .faultline-original.json
                </code>
                <code>
                  PYTHONPATH=backend uv run python -m chaos.connected.connector
                  run --config examples/connected-shop/original.json
                  --credentials .faultline-original.json
                </code>
                <small>
                  Run from the repository root. Refresh environments above after
                  enrollment. For your own application, configure instrumented
                  operations and local workload bindings.
                </small>
              </div>
              <h3>Inspect an infrastructure export</h3>
              <p>
                Imports create inventory only. They do not grant execution
                access.
              </p>
              <label>
                Import format
                <select
                  value={format}
                  onChange={(e) => setFormat(e.target.value)}
                >
                  <option value="manifest">Faultline manifest</option>
                  <option value="compose">Docker Compose JSON export</option>
                  <option value="terraform">Terraform JSON export</option>
                  <option value="kubernetes">Kubernetes JSON export</option>
                </select>
              </label>
              <label>
                Environment name
                <input
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                />
              </label>
              <button
                className="connected-secondary"
                onClick={() => file.current?.click()}
              >
                <Upload size={15} />
                Import JSON inventory
              </button>
              <input
                ref={file}
                type="file"
                accept=".json"
                hidden
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f)
                    act(async () => {
                      if (f.size > 5_000_000)
                        throw Error("Export exceeds 5 MB");
                      setInventoryPreview(
                        await api("/import", {
                          format,
                          payload: JSON.parse(await f.text()),
                          name: newName,
                          environment: "staging",
                        }),
                      );
                    });
                  e.target.value = "";
                }}
              />
              {inventoryPreview && (
                <div className="connected-card">
                  <b>
                    {inventoryPreview.resources.length} resources ·{" "}
                    {inventoryPreview.links.length} configured links
                  </b>
                  {inventoryPreview.warnings.map((w: string) => (
                    <p key={w}>{w}</p>
                  ))}
                  <button
                    onClick={() =>
                      act(async () => {
                        const value = await api("/environments", {
                          inventory: inventoryPreview,
                          workloads: [],
                          capabilities: [],
                          allow_production: false,
                        });
                        setEnvs(await api("/environments"));
                        await loadEnvironment(value.environment.id);
                        setInventoryPreview(null);
                      })
                    }
                  >
                    Use as inventory-only board
                  </button>
                  <small>
                    Execution remains unavailable until a connector is enrolled.
                  </small>
                </div>
              )}
              <p className="connected-note">
                Raw Terraform values can contain secrets. The importer extracts
                only allowed operational metadata and discards raw values. Do
                not upload credentials.
              </p>
              {env && (
                <>
                  <h3>Continuous traces</h3>
                  <label>
                    <input
                      type="checkbox"
                      checked={liveTelemetry}
                      onChange={(e) => {
                        setLiveTelemetry(e.target.checked);
                        setTraceBatch(null);
                        setStoryIndex(0);
                      }}
                    />{" "}
                    Follow live telemetry
                  </label>
                  <p>{telemetryStatus}</p>
                  {liveTelemetry && signals && (
                    <details>
                      <summary>Recent metrics & log metadata</summary>
                      {signals.metrics.rows
                        .slice(-12)
                        .map((m: any, i: number) => (
                          <p key={i}>
                            {m.service || "Unmapped"} · {m.name} · {m.unit}
                            <br />
                            {JSON.stringify(m.values)}
                          </p>
                        ))}
                      {signals.logs.rows.slice(-12).map((l: any, i: number) => (
                        <p key={i}>
                          {l.service || "Unmapped"} · severity {l.severity} ·
                          trace {l.trace_id || "unreported"}
                        </p>
                      ))}
                      <small>
                        Recent observations only. Temporal coincidence does not
                        establish causality; raw log messages are omitted.
                      </small>
                    </details>
                  )}
                  <code>/api/connected/agent/{env.id}/v1/traces</code>
                  <small>
                    OTLP HTTP JSON with connector bearer authentication. Spans
                    older than 60 seconds are not shown as current health.
                    Metric points and log metadata use the corresponding
                    /v1/metrics and /v1/logs endpoints.
                  </small>
                  <h3>Import existing trace evidence</h3>
                  <button onClick={() => traceFile.current?.click()}>
                    <FileJson size={15} />
                    Import OTLP JSON
                  </button>
                  <input
                    type="file"
                    accept=".json"
                    ref={traceFile}
                    hidden
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f)
                        act(async () => {
                          if (f.size > 2_000_000)
                            throw Error("Trace batch exceeds 2 MB");
                          await api(
                            "/environments/" + env.id + "/traces",
                            JSON.parse(await f.text()),
                          );
                          setTraces(
                            await api("/environments/" + env.id + "/traces"),
                          );
                          setEnv(await api("/environments/" + env.id));
                        });
                      e.target.value = "";
                    }}
                  />
                  {traces.map((t) => (
                    <div className="connected-card" key={t.id}>
                      {t.spans.length} spans imported ·{" "}
                      {t.spans.filter((s: any) => !s.service).length} unmapped
                      <p>
                        Imported traces are separate from experiment results and
                        do not prove an injection occurred.
                      </p>
                      <button
                        onClick={() => {
                          setLiveTelemetry(false);
                          setTraceBatch(t);
                          setRun(null);
                          setStoryIndex(0);
                          setFollow(true);
                        }}
                      >
                        Explore observed paths
                      </button>
                    </div>
                  ))}
                </>
              )}
            </>
          )}
          {panel === "experiment" && (
            <>
              <span className="observed-kicker">
                EXECUTE WITHIN A KNOWN SCOPE
              </span>
              <h2>Design an experiment</h2>
              {env?.inventory.environment === "production" && (
                <details>
                  <summary>Open a shared plan for review</summary>
                  <label>
                    Reviewed plan ID
                    <input
                      value={reviewId}
                      onChange={(e) => setReviewId(e.target.value)}
                    />
                  </label>
                  <button
                    disabled={!reviewId || busy}
                    onClick={() =>
                      act(async () => {
                        const saved = await api(
                          "/plans/" + encodeURIComponent(reviewId.trim()),
                        );
                        if (saved.plan.environment_id !== env.id)
                          throw Error("Plan belongs to another environment");
                        setPlan(saved.plan);
                        setRaw(JSON.stringify(saved.plan.program, null, 2));
                        setReview(saved);
                        setConfirmation("");
                      })
                    }
                  >
                    Load reviewed plan
                  </button>
                </details>
              )}
              {!plan ? (
                <p>
                  Select an environment with an enrolled connector and a
                  registered workload.
                </p>
              ) : (
                <>
                  <label>
                    Workload
                    <select
                      value={plan.workload}
                      onChange={(e) =>
                        edit({ ...plan, workload: e.target.value })
                      }
                    >
                      {env.workloads.map((w: any) => (
                        <option key={w.id} value={w.id}>
                          {w.steps?.length
                            ? `${w.steps.length}-step journey`
                            : `${w.method} ${w.path}`}{" "}
                          · {w.id}
                        </option>
                      ))}
                    </select>
                  </label>
                  {env.workloads.find((w: any) => w.id === plan.workload)?.steps
                    ?.length > 0 && (
                    <details>
                      <summary>Review journey steps</summary>
                      <ol>
                        {env.workloads
                          .find((w: any) => w.id === plan.workload)
                          .steps.map((s: any) => (
                            <li key={s.id}>
                              {s.method} {s.path} · expect {s.expected_status}
                            </li>
                          ))}
                      </ol>
                    </details>
                  )}
                  <label>
                    Instrumented target
                    <select
                      value={plan.target}
                      onChange={(e) => {
                        const c = env.capabilities.find(
                          (c: any) => c.target === e.target.value,
                        );
                        const program =
                          c.adapter === "application-hook"
                            ? {
                                title: "Selected call response",
                                protocol: c.protocols[0],
                                traffic: [],
                                rules: [
                                  {
                                    resource: c.resources[0],
                                    operation: c.operations[0],
                                    caller: null,
                                    every_n: 1,
                                    after_calls: 0,
                                    actions: [
                                      {
                                        type: "error",
                                        code:
                                          c.protocols[0] === "sql"
                                            ? "42P01"
                                            : "503",
                                        message: "Injected dependency error",
                                        delay_ms: 0,
                                      },
                                    ],
                                  },
                                ],
                              }
                            : null;
                        edit({
                          ...plan,
                          target: c.target,
                          adapter: c.adapter,
                          template: c.template,
                          program,
                        });
                        setRaw(JSON.stringify(program, null, 2));
                        setJsonError("");
                      }}
                    >
                      {env.capabilities.map((c: any) => (
                        <option key={c.target + c.adapter} value={c.target}>
                          {c.target} · {c.adapter}
                        </option>
                      ))}
                    </select>
                  </label>
                  <div className="connected-chat">
                    <h3>Describe the failure</h3>
                    <div role="log" aria-live="polite">
                      {chat.map((m, i) => (
                        <p key={i} className={m.role}>
                          {m.content}
                        </p>
                      ))}
                    </div>
                    {question && (
                      <p className="connected-question">{question}</p>
                    )}
                    <textarea
                      aria-label="Connected agent instruction"
                      value={message}
                      onChange={(e) => setMessage(e.target.value)}
                      placeholder="Fail every third SELECT on products; keep other calls working…"
                    />
                    <button
                      disabled={!message.trim() || busy || !llm}
                      onClick={() =>
                        act(async () => {
                          const user = { role: "user", content: message };
                          const v = await api("/chat", {
                            environment_id: env.id,
                            message,
                            draft: plan,
                            history: chat.slice(-12),
                            use_llm: true,
                          });
                          setChat([
                            ...chat,
                            user,
                            {
                              role: "assistant",
                              content:
                                v.question ||
                                "A supported plan is ready for review.",
                            },
                          ]);
                          setQuestion(v.question);
                          setMessage("");
                          if (v.plan) {
                            edit(v.plan);
                            setRaw(JSON.stringify(v.plan.program, null, 2));
                            setJsonError("");
                          }
                        })
                      }
                    >
                      Build a plan <ArrowRight size={14} />
                    </button>
                    {!llm && (
                      <small>
                        LLM unavailable. Configure CHAOS_LLM_API_KEY or edit the
                        exact program below.
                      </small>
                    )}
                  </div>
                  {plan.adapter === "application-hook" && (
                    <details open className="program-editor">
                      <summary>Exact call-response program</summary>
                      <textarea
                        aria-label="Connected response program"
                        value={raw}
                        spellCheck={false}
                        onChange={(e) => {
                          setRaw(e.target.value);
                          setReview(null);
                          try {
                            const p = JSON.parse(e.target.value);
                            edit({ ...plan, program: p });
                            setJsonError("");
                          } catch {
                            setJsonError(
                              "Program must be valid JSON before review.",
                            );
                          }
                        }}
                      />
                      {jsonError && <small role="alert">{jsonError}</small>}
                      <small>
                        These rules execute at instrumented call sites. No
                        synthetic workload shares are used.
                      </small>
                    </details>
                  )}
                  <div className="connected-fields">
                    <label>
                      Requests / phase
                      <input
                        aria-label="Requests per phase"
                        type="number"
                        min="1"
                        max="20"
                        value={plan.requests_per_phase}
                        onChange={(e) =>
                          edit({ ...plan, requests_per_phase: +e.target.value })
                        }
                      />
                    </label>
                    <label>
                      Fault expiry · seconds
                      <input
                        type="number"
                        min="1"
                        max="60"
                        value={plan.fault_ttl_seconds}
                        onChange={(e) =>
                          edit({ ...plan, fault_ttl_seconds: +e.target.value })
                        }
                      />
                    </label>
                    <label>
                      Expected HTTP
                      <input
                        type="number"
                        value={plan.expected_status}
                        onChange={(e) =>
                          edit({ ...plan, expected_status: +e.target.value })
                        }
                      />
                    </label>
                    <label>
                      Latency budget · ms
                      <input
                        type="number"
                        value={plan.max_latency_ms}
                        onChange={(e) =>
                          edit({ ...plan, max_latency_ms: +e.target.value })
                        }
                      />
                    </label>
                    <label>
                      Stop after failures
                      <input
                        type="number"
                        min="1"
                        max="20"
                        value={plan.stop_after_failures}
                        onChange={(e) =>
                          edit({
                            ...plan,
                            stop_after_failures: +e.target.value,
                          })
                        }
                      />
                    </label>
                  </div>
                  <details className="program-editor">
                    <summary>
                      Business correctness assertions ({plan.assertions.length})
                    </summary>
                    <p>JSON paths and expected values, scoped to a phase.</p>
                    <textarea
                      aria-label="Business assertions"
                      value={assertionRaw}
                      onChange={(e) => {
                        setAssertionRaw(e.target.value);
                        setReview(null);
                        try {
                          const a = JSON.parse(e.target.value);
                          if (!Array.isArray(a)) throw Error();
                          edit({ ...plan, assertions: a });
                          setAssertionError("");
                        } catch {
                          setAssertionError(
                            "Assertions must be a valid JSON array before review.",
                          );
                        }
                      }}
                    />
                    <button
                      onClick={() =>
                        edit({
                          ...plan,
                          assertions: [
                            {
                              phase: "fault",
                              path: "checkout_enabled",
                              equals: false,
                            },
                            { phase: "fault", path: "degraded", equals: true },
                          ],
                        })
                      }
                    >
                      Add read-only catalog fallback checks
                    </button>
                  </details>
                  {assertionError && (
                    <p className="connected-error" role="alert">
                      {assertionError}
                    </p>
                  )}
                  <button
                    className="connected-primary"
                    disabled={
                      busy || !!jsonError || !!assertionError || env.stop_latch
                    }
                    onClick={() =>
                      act(async () => setReview(await api("/plans", plan)))
                    }
                  >
                    Review executable plan <Shield size={15} />
                  </button>
                  {review && (
                    <div className="connected-review">
                      <span className="observed-kicker">
                        BOUND TO THIS INVENTORY REVISION
                      </span>
                      <h3>{review.plan.title}</h3>
                      <p>
                        {plan.requests_per_phase * 3} real requests ·{" "}
                        {plan.target} · {plan.adapter}
                      </p>
                      <p>
                        Automatic fault expiry: {plan.fault_ttl_seconds}s. Stop
                        threshold: {plan.stop_after_failures} failed requests
                        per phase.
                      </p>
                      <code>Plan {review.digest.slice(0, 16)}</code>
                      {env.inventory.environment === "production" && (
                        <div className="connected-card">
                          <p>
                            Independent administrator approval expires after ten
                            minutes and authorizes one launch.
                          </p>
                          <code>{review.id}</code>
                          <button
                            onClick={() =>
                              act(async () =>
                                setReview(
                                  await api(
                                    "/plans/" + review.id + "/approve",
                                    { reviewed_digest: review.digest },
                                  ),
                                ),
                              )
                            }
                          >
                            Approve reviewed plan
                          </button>
                          {review.approval && (
                            <p>Approved by {review.approval.actor}</p>
                          )}
                        </div>
                      )}
                      <label>
                        Confirm environment name
                        <input
                          aria-label="Confirm connected environment"
                          placeholder={env.inventory.name}
                          value={confirmation}
                          onChange={(e) => setConfirmation(e.target.value)}
                        />
                      </label>
                      <button
                        className="connected-primary"
                        disabled={
                          busy || !online || confirmation !== env.inventory.name
                        }
                        onClick={() =>
                          act(async () => {
                            const r = await api("/runs", {
                              plan_id: review.id,
                              reviewed_digest: review.digest,
                              environment_confirmation: confirmation,
                            });
                            setLiveTelemetry(false);
                            setRun(r);
                            setTraceBatch(null);
                            setPanel("evidence");
                            setReview(null);
                          })
                        }
                      >
                        <Play size={15} />
                        Run connected experiment
                      </button>
                    </div>
                  )}
                </>
              )}
            </>
          )}
          {panel === "evidence" && (
            <>
              <span className="observed-kicker">IMMUTABLE RUN RECORDS</span>
              <h2>What actually happened</h2>
              <label>
                Recorded run
                <select
                  aria-label="Recorded connected run"
                  value={run?.id || ""}
                  onChange={(e) =>
                    act(async () => {
                      if (!e.target.value) {
                        setRun(null);
                        return;
                      }
                      setLiveTelemetry(false);
                      setRun(await api("/runs/" + e.target.value));
                      setTraceBatch(null);
                      setComparison(null);
                    })
                  }
                >
                  <option value="">Select a run</option>
                  {runs.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.id.slice(0, 8)} · {r.status} ·{" "}
                      {r.assessment?.passed ? "PASS" : "CHECK"}
                    </option>
                  ))}
                </select>
              </label>
              {run && (
                <>
                  <div
                    className={`connected-verdict ${run.assessment?.passed ? "passed" : ""}`}
                  >
                    <b>
                      {run.assessment
                        ? run.assessment.passed
                          ? "Acceptance passed"
                          : "Acceptance not met"
                        : run.status + " · collecting evidence"}
                    </b>
                    <span>
                      {run.evidence?.observed_revision ||
                        "Waiting for source revision"}
                    </span>
                    <small>
                      Cleanup: {run.cleanup} ·{" "}
                      {run.evidence?.duration_ms
                        ? (run.evidence.duration_ms / 1000).toFixed(2) + "s"
                        : ""}
                    </small>
                  </div>
                  {run.error || run.evidence?.error ? (
                    <p className="connected-error">
                      {run.error || run.evidence.error}
                    </p>
                  ) : null}
                  {["queued", "running", "stop-requested"].includes(
                    run.status,
                  ) && (
                    <button
                      className="connected-stop"
                      onClick={() =>
                        act(async () =>
                          setRun(await api("/runs/" + run.id + "/stop", {})),
                        )
                      }
                    >
                      Stop this run
                    </button>
                  )}
                  {(run.assessment || run.progress?.assessment) && (
                    <>
                      <div className="phase-results">
                        {Object.entries(
                          (run.assessment || run.progress.assessment).phases,
                        ).map(([p, v]: any) => (
                          <button
                            key={p}
                            className={phase === p ? "active" : ""}
                            onClick={() => setPhase(p)}
                          >
                            <b>{p}</b>
                            <span>
                              {v.failures} / {v.requests} failed checks
                            </span>
                            <small>
                              Sample p95 {v.p95_ms?.toFixed(1) ?? "—"} ms
                            </small>
                          </button>
                        ))}
                      </div>
                      <p className="connected-note">
                        {
                          (run.assessment || run.progress.assessment).coverage
                            .note
                        }
                      </p>
                      <h3>Recorded observations</h3>
                      <div className="observation-list">
                        {observations.map((o, i) => (
                          <button
                            className={i === storyIndex ? "active" : ""}
                            key={i}
                            onClick={() => {
                              setStoryIndex(i);
                              setFollow(true);
                            }}
                          >
                            <span
                              className={
                                o.failed ? "failure-dot" : "success-dot"
                              }
                            />
                            <div>
                              <b>{o.title}</b>
                              <small>
                                {o.service} · {o.source}
                              </small>
                            </div>
                            <ArrowRight size={12} />
                          </button>
                        ))}
                      </div>
                    </>
                  )}
                  {(run.evidence?.events || []).map((e: any, i: number) => (
                    <p className="recorded-event" key={i}>
                      <small>{date(e.timestamp)}</small>
                      {e.message}
                    </p>
                  ))}
                  <button
                    onClick={() =>
                      act(async () =>
                        setExplanation(
                          await api("/runs/" + run.id + "/explanation"),
                        ),
                      )
                    }
                  >
                    Explain with evidence links
                  </button>
                  {explanation && (
                    <details open>
                      <summary>Recorded facts and limits</summary>
                      {explanation.facts.map((f: any, i: number) => (
                        <p key={i}>
                          {f.text}
                          <br />
                          <a
                            href={f.evidence_url}
                            target="_blank"
                            rel="noreferrer"
                          >
                            Inspect recorded evidence ↗
                          </a>
                        </p>
                      ))}
                      {explanation.limits.map((l: string) => (
                        <small key={l}>{l}</small>
                      ))}
                    </details>
                  )}
                  <button
                    onClick={() =>
                      download(run, `faultline-evidence-${run.id}.json`)
                    }
                  >
                    <Download size={15} />
                    Export evidence bundle
                  </button>
                </>
              )}
              {env && (
                <details>
                  <summary
                    onClick={() =>
                      api("/environments/" + env.id + "/audit").then(setAudit)
                    }
                  >
                    Audit trail
                  </summary>
                  {audit.map((a) => (
                    <p key={a.seq} className="recorded-event">
                      <small>{date(a.at)}</small>
                      {a.action} · {a.subject.slice(0, 8)}
                    </p>
                  ))}
                </details>
              )}
            </>
          )}
          {panel === "improve" && (
            <>
              {env && (
                <>
                  <button
                    onClick={() =>
                      act(async () =>
                        setIdeas(
                          await api("/environments/" + env.id + "/hypotheses"),
                        ),
                      )
                    }
                  >
                    Suggest executable experiments
                  </button>
                  {ideas.map((idea, i) => (
                    <article className="connected-card" key={i}>
                      <h3>{idea.title}</h3>
                      <p>{idea.evidence}</p>
                      <p>{idea.hypothesis}</p>
                      <small>{idea.unknown}</small>
                      <button
                        onClick={() => {
                          edit(idea.plan);
                          setRaw(JSON.stringify(idea.plan.program, null, 2));
                          setPanel("experiment");
                        }}
                      >
                        Review this experiment
                      </button>
                    </article>
                  ))}
                </>
              )}
              <span className="observed-kicker">
                EVIDENCE → CHANGE → REPEAT
              </span>
              <h2>Test the improvement</h2>
              <p>
                Recommendations remain hypotheses until another comparable run
                supports them.
              </p>
              {!run?.assessment && (
                <p>Select a completed run in Evidence first.</p>
              )}
              {run?.recommendations?.map((r: any) => (
                <article className="recommendation-card" key={r.id}>
                  <small>{r.status.toUpperCase()}</small>
                  <h3>{r.title}</h3>
                  <p>{r.evidence}</p>
                  <b>Proposed change</b>
                  <p>{r.proposal}</p>
                  <b>How to verify</b>
                  <p>{r.verification}</p>
                  <small>{r.tradeoff}</small>
                  {r.references.map((link: string, i: number) => (
                    <a href={link} target="_blank" rel="noreferrer" key={link}>
                      Engineering reference {i + 1} ↗
                    </a>
                  ))}
                </article>
              ))}
              <h3>Compare equivalent runs</h3>
              <p>
                Select the earlier run. The currently selected run is the
                candidate. Workload, selectors, timings and acceptance checks
                must match.
              </p>
              <input
                aria-label="Baseline run ID"
                value={before}
                onChange={(e) => setBefore(e.target.value)}
                placeholder="Earlier run ID"
              />
              <button
                disabled={!before || !run?.assessment}
                onClick={() =>
                  act(async () =>
                    setComparison(
                      await api(
                        `/compare?before=${encodeURIComponent(before)}&after=${run.id}`,
                      ),
                    ),
                  )
                }
              >
                <GitCompareArrows size={15} />
                Compare evidence
              </button>
              {comparison && (
                <div className="connected-card">
                  <b>
                    {comparison.verified_for_this_experiment
                      ? "Improvement verified for this experiment"
                      : "Improvement not established"}
                  </b>
                  {comparison.phases.map((p: any) => (
                    <p key={p.phase}>
                      {p.phase}: {p.before.failures} → {p.after.failures} failed
                      checks; p95 delta {p.p95_delta_ms?.toFixed(1) ?? "—"} ms
                    </p>
                  ))}
                  <small>{comparison.limitations}</small>
                </div>
              )}
              {run?.plan && (
                <button
                  className="connected-secondary"
                  onClick={() => {
                    edit({ ...run.plan, environment_id: env.id });
                    setRaw(JSON.stringify(run.plan.program, null, 2));
                    setPanel("experiment");
                  }}
                >
                  Repeat this contract on the selected environment{" "}
                  <ArrowRight size={14} />
                </button>
              )}
            </>
          )}
        </aside>
      </main>
    </div>
  );
}
export default function ConnectedWorkspace({ onExit }: { onExit: () => void }) {
  return (
    <ReactFlowProvider>
      <Workspace onExit={onExit} />
    </ReactFlowProvider>
  );
}
