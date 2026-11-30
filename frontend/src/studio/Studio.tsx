import { useEffect, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowRight,
  Check,
  CheckCircle2,
  ChevronRight,
  Code2,
  Download,
  FileCode2,
  GitCompareArrows,
  Layers3,
  LoaderCircle,
  Pause,
  Play,
  Plus,
  Radio,
  ShieldCheck,
  Square,
  Upload,
  X,
  XCircle,
  Zap,
} from "lucide-react";
import RequestScene from "./RequestScene";
import { api, json, type Project, type Run, type Invocation } from "./types";

type History = {
  id: string;
  status: string;
  project_name: string;
  revision: string;
  passed?: boolean;
};
type Target = { id: string; name: string; url: string; method: string };
const done = (r: Run | null) =>
  !r || ["complete", "failed", "cancelled", "interrupted"].includes(r.status);
const PY_FIX = `import json\nfrom faultline_backend import request\nfrom catalog import PRODUCTS\n\ndef handler(event, context):\n    if event['requestContext']['http']['method'] != 'GET' or event['rawPath'] != '/products':\n        return {'statusCode': 404, 'body': json.dumps({'error': 'Route not found'})}\n    try:\n        inventory = request('inventory')\n        if inventory['status'] == 200:\n            return {'statusCode': 200, 'body': inventory['body']}\n    except TimeoutError:\n        pass\n    # A read-only fallback: do not claim live inventory or allow checkout.\n    return {'statusCode': 200, 'body': json.dumps({\n        'products': PRODUCTS, 'degraded': True, 'checkout_enabled': False\n    })}\n`;
const NODE_FIX = `const { request } = require('./faultline_backend.cjs');\nexports.handler = async (event) => {\n  if (event.requestContext.http.method !== 'GET' || event.rawPath !== '/products')\n    return { statusCode: 404, body: JSON.stringify({error: 'Route not found'}) };\n  try {\n    const inventory = await request('inventory');\n    if (inventory.status === 200) return {statusCode: 200, body: inventory.body};\n  } catch (error) {\n    if (!String(error).includes('timeout')) throw error;\n  }\n  return {statusCode: 200, body: JSON.stringify({\n    products: [{sku: 'tee-m', name: 'Everyday tee', price_cents: 2500}],\n    degraded: true, checkout_enabled: false\n  })};\n};\n`;
function download(name: string, data: unknown) {
  const u = URL.createObjectURL(
    new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
  );
  const a = document.createElement("a");
  a.href = u;
  a.download = name;
  a.click();
  URL.revokeObjectURL(u);
}
export default function Studio() {
  const [project, setProject] = useState<Project | null>(null),
    [file, setFile] = useState("app.py"),
    [projects, setProjects] = useState<Project[]>([]);
  const [run, setRun] = useState<Run | null>(null),
    [history, setHistory] = useState<History[]>([]),
    [selected, setSelected] = useState(1),
    [rowIndex, setRowIndex] = useState(0);
  const [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [busy, setBusy] = useState(false),
    [dirty, setDirty] = useState(false);
  const [method, setMethod] = useState("GET"),
    [path, setPath] = useState("/products"),
    [body, setBody] = useState(""),
    [fault, setFault] = useState("status"),
    [faultTarget, setFaultTarget] = useState("inventory"),
    [latency, setLatency] = useState(1200),
    [status, setStatus] = useState(503),
    [every, setEvery] = useState(1);
  const [count, setCount] = useState(1),
    [concurrency, setConcurrency] = useState(1),
    [deadline, setDeadline] = useState(5000),
    [budget, setBudget] = useState(3000),
    [expected, setExpected] = useState(200),
    [jsonPath, setJsonPath] = useState(""),
    [jsonValue, setJsonValue] = useState("true");
  const [mode, setMode] = useState("fixture"),
    [targets, setTargets] = useState<Target[]>([]),
    [targetIds, setTargetIds] = useState<string[]>([]),
    [connect, setConnect] = useState(false),
    [targetName, setTargetName] = useState("inventory"),
    [targetUrl, setTargetUrl] = useState("http://127.0.0.1:8091/api/products"),
    [targetMethod, setTargetMethod] = useState("GET"),
    [token, setToken] = useState(""),
    [privateOk, setPrivateOk] = useState(false),
    [authorized, setAuthorized] = useState(false);
  const [storyOpen, setStoryOpen] = useState(false);
  const [replay, setReplay] = useState(false),
    [beat, setBeat] = useState(0);
  const [before, setBefore] = useState(""),
    [comparison, setComparison] = useState<any>(null),
    [routes, setRoutes] = useState<
      { method: string; path: string; summary: string; body: unknown }[]
    >([]);
  const zip = useRef<HTMLInputElement>(null),
    openapi = useRef<HTMLInputElement>(null),
    evidence = useRef<HTMLElement>(null);
  const running = !done(run),
    row = run?.invocations[rowIndex];
  const story = row
    ? [
        {
          node: 0,
          title: "A request enters the handler.",
          text: `${String((run?.experiment.request as any)?.method || "GET")} ${String((run?.experiment.request as any)?.path || "/")} · ${row.phase} invocation ${row.index}. This is a replay of recorded evidence.`,
        },
        {
          node: 1,
          title: "Your application executes.",
          text: row.calls.length
            ? `The handler made ${row.calls.length} brokered dependency call${row.calls.length === 1 ? "" : "s"}. The call-site evidence is recorded below.`
            : "No brokered dependency call was recorded. The handler may have returned early or used a different code path.",
        },
        ...row.calls.map((c) => ({
          node: 2,
          title: c.injected
            ? `${c.target}: ${c.fault} injected.`
            : `${c.target}: dependency called.`,
          text: `${c.source?.file ? `${c.source.file}:${c.source.line} · ` : ""}${c.error || `HTTP ${c.status}`} · ${c.elapsed_ms.toFixed(1)} ms. ${c.transport === "http" ? "The broker sent a real HTTP request." : c.transport === "fixture" ? "The local fixture answered." : "The selected call was replaced; no HTTP request was sent."}`,
        })),
        {
          node: 1,
          title: row.error
            ? "The handler raised an error."
            : `The handler returned HTTP ${row.response?.status}.`,
          text:
            row.error ||
            `${row.passed ? "The configured checks passed." : "The configured checks failed."} Inspect the response body and assertions below before deciding whether this is acceptable application behavior.`,
        },
      ]
    : [];
  useEffect(() => {
    if (!replay || !story.length) return;
    const timer = setTimeout(
      () =>
        setBeat((n) => {
          if (n >= story.length - 1) {
            setReplay(false);
            return n;
          }
          return n + 1;
        }),
      4500,
    );
    return () => clearTimeout(timer);
  }, [replay, beat, row?.request_id]);
  useEffect(() => {
    if (story.length && story[beat]) setSelected(story[beat].node);
  }, [beat, row?.request_id]);
  useEffect(() => {
    const id = sessionStorage.getItem("faultline-active-experiment");
    if (id)
      api<Run>("/runs/" + id)
        .then((r) => {
          setRun(r);
          setRowIndex(Math.max(0, r.invocations.length - 1));
        })
        .catch(() => sessionStorage.removeItem("faultline-active-experiment"));
  }, []);

  const refresh = async () => {
    const [p, h, t] = await Promise.all([
      api<Project[]>("/projects"),
      api<History[]>("/runs"),
      api<Target[]>("/targets"),
    ]);
    setProjects(p);
    setHistory(h);
    setTargets(t);
  };
  const accept = (p: Project) => {
    setProject(p);
    const module = p.handler.slice(0, p.handler.lastIndexOf("."));
    const entry =
      module +
      (p.runtime === "python"
        ? ".py"
        : /\.(mjs|cjs|js)$/.test(module)
          ? ""
          : ".js");
    setFile(p.files[entry] !== undefined ? entry : Object.keys(p.files)[0]);
    setDirty(false);
  };
  const attempt = async (fn: () => Promise<void>) => {
    setError("");
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      setError(String(e instanceof Error ? e.message : e));
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => {
    let live = true;
    Promise.all([
      api<Project>("/presets/python"),
      api<Project[]>("/projects"),
      api<History[]>("/runs"),
      api<Target[]>("/targets"),
    ])
      .then(([p, ps, h, t]) => {
        if (live) {
          const handoff = sessionStorage.getItem("faultline-studio-handoff");
          if (handoff) {
            accept(JSON.parse(handoff));
            sessionStorage.removeItem("faultline-studio-handoff");
            setNotice(
              "Architecture source imported with an HTTP wrapper. Set the JSON body for handle(event), and use faultline_backend.request for dependency fault injection.",
            );
          } else {
            accept(p);
          }
          setProjects(ps);
          setHistory(h);
          setTargets(t);
        }
      })
      .catch((e) => live && setError(e.message));
    return () => {
      live = false;
    };
  }, []);
  useEffect(() => {
    if (!run || done(run)) return;
    let live = true;
    const id = run.id;
    const poll = setInterval(() => {
      api<Run>("/runs/" + id)
        .then((r) => {
          if (!live) return;
          setRun(r);
          setRowIndex(Math.max(0, r.invocations.length - 1));
          if (done(r)) {
            clearInterval(poll);
            void refresh().catch((e) => setError(e.message));
          }
        })
        .catch((e) => {
          if (live) setError(e.message);
        });
    }, 900);
    return () => {
      live = false;
      clearInterval(poll);
    };
  }, [run?.id, run?.status]);
  const save = async () => {
    if (!project) throw Error("Load a project first");
    const p = await api<Project>(
      project.id ? "/projects/" + project.id : "/projects",
      json(project, project.id ? "PUT" : "POST"),
    );
    setProject(p);
    setDirty(false);
    return p;
  };
  const start = () =>
    attempt(async () => {
      const p = await save();
      const spec = {
        project_id: p.id,
        mode,
        target_ids: mode === "connected" ? targetIds : [],
        request: { method, path, body: body.trim() ? JSON.parse(body) : null },
        fault: {
          kind: fault,
          target: faultTarget,
          status,
          latency_ms: latency,
          every_n: every,
        },
        requests_per_phase: count,
        concurrency,
        timeout_ms: deadline,
        expected_status: expected,
        max_latency_ms: budget,
        expected_json_path: jsonPath,
        expected_json_value: jsonPath ? JSON.parse(jsonValue) : null,
      };
      const r = await api<{ id: string }>("/runs", json(spec));
      sessionStorage.setItem("faultline-active-experiment", r.id);
      setReplay(false);
      setBeat(0);
      setRun(await api<Run>("/runs/" + r.id));
      setComparison(null);
      setRowIndex(0);
      setNotice(
        "Each phase runs your handler in a fresh container. Dependency preparation may take a minute.",
      );
      void refresh();
    });
  const change = (next: Partial<Project>) => {
    if (project) {
      setProject({ ...project, ...next });
      setDirty(true);
    }
  };
  const replace = async (p: Promise<Project>) => {
    if (dirty && !window.confirm("Replace unsaved source changes?")) return;
    accept(await p);
    setNotice("Project loaded. Review the handler and experiment, then run.");
  };
  const importZip = (f: File) =>
    attempt(async () => {
      if (dirty && !window.confirm("Replace unsaved source changes?")) return;
      const result = await api<{ project: Project; skipped: string[] }>(
        "/import/zip",
        {
          method: "POST",
          headers: { "Content-Type": "application/zip" },
          body: f,
        },
      );
      accept(result.project);
      setNotice(
        "Imported " +
          Object.keys(result.project.files).length +
          " text files. " +
          result.skipped.length +
          " binary, credential or dependency files skipped.",
      );
      await refresh();
    });
  const restoreRun = () => {
    if (
      !run ||
      (dirty &&
        !window.confirm(
          "Replace unsaved changes with this recorded experiment?",
        ))
    )
      return;
    const config = run.experiment as any;
    accept({
      ...run.project,
      id: undefined,
      name: run.project.name + " · restored",
    });
    setMethod(config.request.method);
    setPath(config.request.path);
    setBody(
      config.request.body == null
        ? ""
        : JSON.stringify(config.request.body, null, 2),
    );
    setFault(config.fault.kind);
    setFaultTarget(config.fault.target);
    setStatus(config.fault.status);
    setLatency(config.fault.latency_ms);
    setEvery(config.fault.every_n);
    setCount(config.requests_per_phase);
    setConcurrency(config.concurrency);
    setDeadline(config.timeout_ms);
    setExpected(config.expected_status);
    setBudget(config.max_latency_ms);
    setJsonPath(config.expected_json_path);
    setJsonValue(JSON.stringify(config.expected_json_value));
    setMode(config.mode);
    setTargetIds(
      config.target_ids.filter((id: string) =>
        targets.some((t) => t.id === id),
      ),
    );
    setNotice(
      "Recorded source and experiment restored as a new project. Reconnect any expired backend targets before running.",
    );
  };
  useEffect(() => {
    if (!connect) return;
    const previous = document.activeElement as HTMLElement;
    const dialog = document.querySelector<HTMLElement>(".connect-dialog");
    const focusable = () =>
      Array.from(
        dialog?.querySelectorAll<HTMLElement>(
          'button:not(:disabled),input,select,[tabindex="0"]',
        ) || [],
      );
    focusable()[0]?.focus();
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setConnect(false);
        setToken("");
      }
      if (e.key === "Tab") {
        const all = focusable(),
          first = all[0],
          last = all[all.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last?.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first?.focus();
        }
      }
    };
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("keydown", key);
      previous?.focus();
    };
  }, [connect]);
  const applyFix = () => {
    if (!project) return;
    const name = project.runtime === "python" ? "app.py" : "index.cjs";
    if (
      project.handler !==
      (project.runtime === "python" ? "app.handler" : "index.cjs.handler")
    ) {
      setError(
        "The demonstration fix is for the catalog preset. Edit your custom handler directly.",
      );
      return;
    }
    if (
      !window.confirm(
        "Replace the preset handler with the read-only catalog fallback? This changes application behavior.",
      )
    )
      return;
    change({
      files: {
        ...project.files,
        [name]: project.runtime === "python" ? PY_FIX : NODE_FIX,
        ...(project.runtime === "python"
          ? {
              "catalog.py":
                "PRODUCTS = [{'sku': 'tee-m', 'name': 'Everyday tee', 'price_cents': 2500}]\n",
            }
          : {}),
      },
    });
    setFile(name);
    if (run?.status === "complete") setBefore(run.id);
    setNotice(
      "Fallback applied. It serves a cached catalog and disables checkout. Run again to compare the same assertions.",
    );
  };
  return (
    <div className="studio">
      <header className="studio-nav">
        <a className="studio-brand" href="/">
          <Layers3 size={22} /> faultline<span>LAB</span>
        </a>
        <nav>
          <a href="/">Architecture</a>
          <a href="/studio" aria-current="page">
            Experiment studio
          </a>
          <a href="/docker">Docker lab</a>
        </nav>
        <span className="local-indicator">
          <i /> LOCAL EXECUTION
        </span>
      </header>
      <main>
        <section className="studio-hero">
          <div className="hero-copy">
            <div className="eyebrow">
              <span>02 / EXPERIMENT STUDIO</span>
              <span className="version-pill">REAL CODE. OBSERVED RESULTS.</span>
            </div>
            <h1>
              Find the breaking point.
              <br />
              <em>Before your users do.</em>
            </h1>
            <p>
              Follow a request through your code. Interrupt a dependency.
              <br />
              See what breaks, change it, and prove the difference.
            </p>
            <a className="hero-link" href="#workbench">
              Enter the workbench <ArrowDown size={16} />
            </a>
          </div>
          <RequestScene
            active={running}
            faulted={!!row?.calls.some((c) => c.injected)}
            selected={selected}
            onSelect={(n) => {
              setSelected(n);
              setReplay(false);
            }}
            story={
              story.length
                ? {
                    title: story[Math.min(beat, story.length - 1)].title,
                    text: story[Math.min(beat, story.length - 1)].text,
                    visible: storyOpen,
                  }
                : undefined
            }
          />
        </section>
        <div className="stage-note">
          <span className="stage-number">0{selected + 1}</span>
          <div>
            <strong>
              {
                [
                  "A request with a destination.",
                  "Your source. Actually executed.",
                  "A fault with a precise address.",
                ][selected]
              }
            </strong>
            <p>
              {
                [
                  "Choose a method, route and payload. We adapt the HTTP API v2 contract; no API Gateway is deployed.",
                  "Python or Node runs in a fresh local Docker container. Multi-file imports are supported. This does not reproduce Lambda infrastructure.",
                  "Use the inventory fixture, or connect an authorized backend. Only calls through faultline_backend are brokered and fault-injected.",
                ][selected]
              }
            </p>
          </div>
          {row ? (
            <div className="story-controls">
              <button
                onClick={() => {
                  setBeat(0);
                  setStoryOpen(true);
                  setReplay(true);
                  window.scrollTo({
                    top: 0,
                    behavior: matchMedia("(prefers-reduced-motion: reduce)")
                      .matches
                      ? "instant"
                      : "smooth",
                  });
                }}
              >
                <Play size={13} /> Replay request
              </button>
              <button
                aria-label={
                  replay ? "Pause request story" : "Resume request story"
                }
                onClick={() => {
                  setStoryOpen(true);
                  setReplay(!replay);
                }}
              >
                {replay ? <Pause size={13} /> : <Play size={13} />}
              </button>
              <button
                aria-label="Next request stage"
                disabled={beat >= story.length - 1}
                onClick={() => {
                  setStoryOpen(true);
                  setBeat((n) => n + 1);
                }}
              >
                <ArrowRight size={14} />
              </button>
              <small>
                {Math.min(beat + 1, story.length)} / {story.length}
              </small>
            </div>
          ) : (
            <span className="scope-chip">
              <ShieldCheck size={16} /> No cloud deployment
            </span>
          )}
        </div>
        {error && (
          <div className="studio-alert error" role="alert">
            <XCircle size={18} />
            <span>{error}</span>
            <button onClick={() => setError("")} aria-label="Dismiss error">
              <X size={16} />
            </button>
          </div>
        )}
        {notice && (
          <div className="studio-alert" role="status">
            <CheckCircle2 size={17} />
            <span>{notice}</span>
            <button onClick={() => setNotice("")} aria-label="Dismiss notice">
              <X size={16} />
            </button>
          </div>
        )}
        <section className="workbench" id="workbench">
          <div className="section-heading">
            <div>
              <span className="eyebrow">BUILD → BREAK → UNDERSTAND</span>
              <h2>
                The workbench<span>.</span>
              </h2>
            </div>
            <div className="heading-actions">
              <button
                className="quiet-button"
                onClick={() => zip.current?.click()}
                disabled={busy}
              >
                <Upload size={15} /> Import ZIP
              </button>
              <input
                ref={zip}
                type="file"
                accept=".zip"
                hidden
                onChange={(e) => {
                  if (e.target.files?.[0]) void importZip(e.target.files[0]);
                  e.target.value = "";
                }}
              />
              <button
                className="primary-button"
                disabled={busy || running || !project}
                onClick={start}
              >
                {busy ? (
                  <LoaderCircle className="spin" size={16} />
                ) : (
                  <Play size={16} />
                )}{" "}
                Run experiment <ArrowRight size={16} />
              </button>
            </div>
          </div>
          <div className="bench-grid">
            <aside className="project-pane">
              <div className="pane-title">
                <FileCode2 size={16} /> SOURCE PROJECT
              </div>
              <label>
                Project name
                <input
                  value={project?.name || ""}
                  onChange={(e) => change({ name: e.target.value })}
                />
              </label>
              <div className="segmented">
                {(["python", "node"] as const).map((r) => (
                  <button
                    key={r}
                    aria-pressed={project?.runtime === r}
                    disabled={busy}
                    onClick={() =>
                      attempt(() => replace(api<Project>("/presets/" + r)))
                    }
                  >
                    {r === "python" ? "Python 3.12" : "Node 22"} preset
                  </button>
                ))}
              </div>
              <label>
                Open saved project
                <select
                  value={project?.id || ""}
                  onChange={(e) =>
                    e.target.value &&
                    attempt(() =>
                      replace(api<Project>("/projects/" + e.target.value)),
                    )
                  }
                >
                  <option value="">Unsaved preset</option>
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Handler export
                <input
                  value={project?.handler || ""}
                  onChange={(e) => change({ handler: e.target.value })}
                />
              </label>
              <div className="file-heading">
                <span>FILES / {Object.keys(project?.files || {}).length}</span>
                <button
                  aria-label="Add source file"
                  onClick={() => {
                    const name = window.prompt(
                      "Relative file name, e.g. helpers.py",
                    );
                    if (name && project) {
                      if (name in project.files) {
                        setFile(name);
                        return;
                      }
                      change({ files: { ...project.files, [name]: "" } });
                      setFile(name);
                    }
                  }}
                >
                  <Plus size={15} />
                </button>
              </div>
              <div className="file-tree">
                {Object.keys(project?.files || {}).map((f) => (
                  <button
                    key={f}
                    className={f === file ? "active" : ""}
                    onClick={() => setFile(f)}
                  >
                    <FileCode2 size={14} />
                    <span>{f}</span>
                    {f === file && <ChevronRight size={13} />}
                  </button>
                ))}
              </div>
              <label className="checkbox">
                <input
                  type="checkbox"
                  checked={project?.install_dependencies || false}
                  onChange={(e) =>
                    change({ install_dependencies: e.target.checked })
                  }
                />{" "}
                Install declared dependencies
              </label>
              <p className="micro-copy">
                Optional preparation uses the network for pip or npm. Run only
                projects you trust on this local runner.
              </p>
              <button
                className="quiet-button full"
                disabled={busy || !project}
                onClick={() =>
                  attempt(async () => {
                    await save();
                    await refresh();
                    setNotice(
                      "Source revision saved. Every run keeps its own immutable snapshot.",
                    );
                  })
                }
              >
                <Check size={15} />
                {dirty ? "Save changes" : "Save project"}
              </button>
              <a className="text-link" href="/">
                Open architecture canvas <ArrowRight size={13} />
              </a>
            </aside>
            <div className="editor-pane">
              <div className="editor-toolbar">
                <span>
                  <Code2 size={15} />
                  {file}
                </span>
                <span>
                  {dirty ? "● UNSAVED" : "SOURCE"}
                  <i />
                </span>
              </div>
              <div className="code-editor">
                <pre aria-hidden="true">
                  {(project?.files[file] || "")
                    .split("\n")
                    .map((_, i) => i + 1)
                    .join("\n")}
                </pre>
                <textarea
                  aria-label="Source code"
                  spellCheck={false}
                  value={project?.files[file] || ""}
                  onChange={(e) =>
                    project &&
                    change({
                      files: { ...project.files, [file]: e.target.value },
                    })
                  }
                />
              </div>
              <div className="editor-footer">
                <span>
                  {project?.runtime === "node" ? "JavaScript" : "Python"} ·{" "}
                  {project?.revision?.slice(0, 8) || "new revision"}
                </span>
                <button onClick={applyFix}>
                  Try catalog fallback <ArrowRight size={13} />
                </button>
              </div>
              <div className="request-config">
                <div className="pane-title">
                  01 / INCOMING REQUEST
                  <button onClick={() => openapi.current?.click()}>
                    Import OpenAPI JSON <Upload size={13} />
                  </button>
                </div>
                <input
                  ref={openapi}
                  type="file"
                  accept=".json"
                  hidden
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f)
                      void attempt(async () => {
                        const result = await api<{
                          routes: typeof routes;
                          note: string;
                        }>("/import/openapi", { method: "POST", body: f });
                        setRoutes(result.routes);
                        setNotice(result.note);
                      });
                    e.target.value = "";
                  }}
                />
                {routes.length > 0 && (
                  <label>
                    Imported route
                    <select
                      defaultValue=""
                      onChange={(e) => {
                        const r = routes[Number(e.target.value)];
                        setMethod(r.method);
                        setPath(r.path);
                        setBody(r.body ? JSON.stringify(r.body, null, 2) : "");
                      }}
                    >
                      <option disabled value="">
                        Choose a route
                      </option>
                      {routes.map((r, i) => (
                        <option value={i} key={i}>
                          {r.method} {r.path}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                <div className="request-url">
                  <select
                    aria-label="Request method"
                    value={method}
                    onChange={(e) => setMethod(e.target.value)}
                  >
                    {["GET", "POST", "PUT", "PATCH", "DELETE"].map((m) => (
                      <option key={m}>{m}</option>
                    ))}
                  </select>
                  <input
                    aria-label="Request path"
                    value={path}
                    onChange={(e) => setPath(e.target.value)}
                  />
                </div>
                <label>
                  JSON request body <span>optional</span>
                  <textarea
                    rows={3}
                    value={body}
                    onChange={(e) => setBody(e.target.value)}
                    placeholder={'{ "sku": "tee-m", "quantity": 1 }'}
                  />
                </label>
              </div>
            </div>
            <aside className="fault-pane">
              <div className="pane-title">
                <Zap size={16} /> 02 / THE INTERRUPTION
              </div>
              <label>
                Dependency mode
                <select value={mode} onChange={(e) => setMode(e.target.value)}>
                  <option value="fixture">
                    Inventory fixture · no network
                  </option>
                  <option value="connected">
                    Connected backend · real HTTP
                  </option>
                </select>
              </label>
              {mode === "connected" && (
                <div className="target-list">
                  {targets.map((t) => (
                    <label className="checkbox" key={t.id}>
                      <input
                        type="checkbox"
                        checked={targetIds.includes(t.id)}
                        onChange={(e) =>
                          setTargetIds(
                            e.target.checked
                              ? [...targetIds, t.id]
                              : targetIds.filter((id) => id !== t.id),
                          )
                        }
                      />
                      <span>
                        {t.name}
                        <small>
                          {t.method} {t.url}
                        </small>
                      </span>
                    </label>
                  ))}
                  <button
                    className="quiet-button full"
                    onClick={() => setConnect(true)}
                  >
                    <Plus size={14} /> Connect an endpoint
                  </button>
                </div>
              )}
              <label>
                Fault at named dependency
                <input
                  value={faultTarget}
                  onChange={(e) => setFaultTarget(e.target.value)}
                />
              </label>
              <div className="fault-options">
                {[
                  ["status", "HTTP error", "503, 429…"],
                  ["latency", "Slow response", "Delay each call"],
                  ["timeout", "Timeout", "Throw at call site"],
                  ["none", "Control run", "No injection"],
                ].map(([id, title, desc]) => (
                  <button
                    key={id}
                    aria-pressed={fault === id}
                    onClick={() => setFault(id)}
                  >
                    <span>{title}</span>
                    <small>{desc}</small>
                  </button>
                ))}
              </div>
              {fault === "status" && (
                <label>
                  Injected response status
                  <input
                    type="number"
                    min={400}
                    max={599}
                    value={status}
                    onChange={(e) => setStatus(+e.target.value)}
                  />
                </label>
              )}
              {fault === "latency" && (
                <label>
                  Added latency · ms
                  <input
                    type="number"
                    min={0}
                    max={5000}
                    value={latency}
                    onChange={(e) => setLatency(+e.target.value)}
                  />
                </label>
              )}
              <div className="two-fields">
                <label>
                  Every nth call
                  <input
                    type="number"
                    min={1}
                    max={20}
                    value={every}
                    onChange={(e) => setEvery(+e.target.value)}
                  />
                </label>
                <label>
                  Requests / phase
                  <input
                    type="number"
                    min={1}
                    max={5}
                    value={count}
                    onChange={(e) => setCount(+e.target.value)}
                  />
                </label>
              </div>
              <details>
                <summary>
                  Workload & acceptance <Plus size={14} />
                </summary>
                <div className="two-fields">
                  <label>
                    Concurrency
                    <input
                      type="number"
                      min={1}
                      max={3}
                      value={concurrency}
                      onChange={(e) => setConcurrency(+e.target.value)}
                    />
                  </label>
                  <label>
                    Deadline · ms
                    <input
                      type="number"
                      min={500}
                      max={15000}
                      value={deadline}
                      onChange={(e) => setDeadline(+e.target.value)}
                    />
                  </label>
                  <label>
                    Expected status
                    <input
                      type="number"
                      value={expected}
                      onChange={(e) => setExpected(+e.target.value)}
                    />
                  </label>
                  <label>
                    Latency budget · ms
                    <input
                      type="number"
                      value={budget}
                      onChange={(e) => setBudget(+e.target.value)}
                    />
                  </label>
                </div>
                <label>
                  JSON assertion path
                  <input
                    value={jsonPath}
                    onChange={(e) => setJsonPath(e.target.value)}
                    placeholder="checkout_enabled"
                  />
                </label>
                <label>
                  Expected JSON value
                  <input
                    value={jsonValue}
                    onChange={(e) => setJsonValue(e.target.value)}
                    placeholder="false"
                  />
                </label>
              </details>
              <div className="fault-footnote">
                <ShieldCheck size={17} />
                <p>
                  Three measured phases.
                  <br />
                  <strong>Baseline → fault → recovery.</strong>
                  <br />
                  Each invocation starts a fresh handler. No cloud
                  infrastructure is changed.
                </p>
              </div>
            </aside>
          </div>
        </section>
        <section ref={evidence} className="evidence-section">
          <div className="section-heading">
            <div>
              <span className="eyebrow">OBSERVE, DON'T GUESS</span>
              <h2>
                The evidence<span>.</span>
              </h2>
            </div>
            <div className="heading-actions">
              {running && (
                <button
                  className="quiet-button"
                  onClick={() =>
                    attempt(async () =>
                      setRun(
                        await api<Run>("/runs/" + run!.id + "/stop", json({})),
                      ),
                    )
                  }
                >
                  <Square size={14} /> Stop run
                </button>
              )}
              {run && (
                <button
                  className="quiet-button"
                  onClick={() => {
                    setBeat(0);
                    setStoryOpen(true);
                    setReplay(true);
                    window.scrollTo({
                      top: 0,
                      behavior: matchMedia("(prefers-reduced-motion: reduce)")
                        .matches
                        ? "instant"
                        : "smooth",
                    });
                  }}
                >
                  <Play size={14} /> Replay request
                </button>
              )}
              {run && (
                <button
                  className="quiet-button"
                  onClick={() => download("faultline-" + run.id + ".json", run)}
                >
                  <Download size={15} /> Export evidence
                </button>
              )}
            </div>
          </div>
          <div className="phase-strip">
            {["baseline", "fault", "recovery"].map((p, i) => {
              const rows = run?.invocations.filter((r) => r.phase === p) || [];
              return (
                <button
                  key={p}
                  onClick={() => {
                    const n = run?.invocations.findIndex((r) => r.phase === p);
                    if (n !== undefined && n >= 0) {
                      setRowIndex(n);
                      setBeat(0);
                      setReplay(false);
                    }
                  }}
                  className={`${run?.status === p ? "live" : ""} ${row?.phase === p ? "selected" : ""}`}
                >
                  <span className="phase-index">0{i + 1}</span>
                  <div>
                    <strong>
                      {
                        [
                          "Establish the baseline",
                          "Introduce the fault",
                          "Check recovery",
                        ][i]
                      }
                    </strong>
                    <small>
                      {rows.length
                        ? `${rows.filter((r) => r.passed).length}/${rows.length} invocations meet acceptance`
                        : run?.status === p
                          ? "Executing your code…"
                          : "Awaiting execution"}
                    </small>
                  </div>
                  {rows.length ? (
                    rows.every((r) => r.passed) ? (
                      <CheckCircle2 className="success" size={21} />
                    ) : (
                      <XCircle className="failure" size={21} />
                    )
                  ) : run?.status === p ? (
                    <LoaderCircle className="spin" size={19} />
                  ) : (
                    <span className="phase-dot" />
                  )}
                </button>
              );
            })}
          </div>
          {!run ? (
            <div className="empty-evidence">
              <Radio size={29} />
              <h3>Your first experiment starts with a question.</h3>
              <p>
                What does this endpoint return when its inventory dependency
                fails?
                <br />
                Run the catalog preset to see the actual answer.
              </p>
              <button
                className="text-link"
                onClick={start}
                disabled={busy || !project}
              >
                Run the first experiment <ArrowRight size={16} />
              </button>
            </div>
          ) : (
            <>
              <div className="run-summary" aria-live="polite">
                <span
                  className={
                    run.status === "complete"
                      ? run.passed
                        ? "status good"
                        : "status bad"
                      : "status"
                  }
                >
                  <i />
                  {run.status === "complete"
                    ? run.passed
                      ? "Acceptance met"
                      : "Acceptance failed"
                    : run.status}
                </span>
                <span>
                  {run.summary
                    ? `${run.summary.passed} / ${run.summary.invocations} passing · ${run.summary.backend_calls} dependency calls · ${run.summary.max_ms.toFixed(1)} ms slowest`
                    : running
                      ? "Local Docker is preparing or executing the project."
                      : "Execution stopped."}
                </span>
                <code>{run.project.revision?.slice(0, 8)}</code>
              </div>
              <div className="record-actions">
                <button onClick={restoreRun}>
                  Restore source & experiment <ArrowRight size={13} />
                </button>
                <button
                  onClick={() => download("experiment.json", run.experiment)}
                >
                  Export CI configuration <Download size={13} />
                </button>
              </div>
              {run.error && (
                <div className="studio-alert error">{run.error}</div>
              )}
              {row && (
                <div className="trace-grid">
                  <aside className="invocations">
                    <span className="eyebrow">INVOCATIONS</span>
                    {run.invocations.map((r, i) => (
                      <button
                        key={r.request_id}
                        onClick={() => {
                          setRowIndex(i);
                          setBeat(0);
                          setReplay(false);
                        }}
                        className={i === rowIndex ? "active" : ""}
                      >
                        {r.passed ? (
                          <CheckCircle2 size={16} className="success" />
                        ) : (
                          <XCircle size={16} className="failure" />
                        )}
                        <span>
                          {r.phase} / {r.index}
                        </span>
                        <code>{r.elapsed_ms.toFixed(1)} ms</code>
                      </button>
                    ))}
                  </aside>
                  <Trace
                    row={row}
                    onSource={(name) => {
                      if (name && run.project.files[name] !== undefined) {
                        if (
                          dirty &&
                          !window.confirm(
                            "Open the recorded source snapshot and replace unsaved changes?",
                          )
                        )
                          return;
                        accept({
                          ...run.project,
                          id: undefined,
                          name: run.project.name + " · replay source",
                        });
                        setFile(name);
                        setNotice(
                          "Viewing the immutable source from this run. Saving creates a new project.",
                        );
                        document.getElementById("workbench")?.scrollIntoView({
                          behavior: matchMedia(
                            "(prefers-reduced-motion: reduce)",
                          ).matches
                            ? "instant"
                            : "smooth",
                        });
                      }
                    }}
                  />
                </div>
              )}
            </>
          )}
        </section>
        <section className="history-section">
          <div>
            <span className="eyebrow">CLOSE THE LOOP</span>
            <h2>A fix deserves proof.</h2>
            <p>
              Keep the request, fault and acceptance criteria identical.
              <br />
              Change your code, run again, and compare the recorded outcomes.
            </p>
            <div className="compare-controls">
              <select
                aria-label="Baseline experiment"
                value={before}
                onChange={(e) => setBefore(e.target.value)}
              >
                <option value="">Choose a previous completed run</option>
                {history
                  .filter((h) => h.status === "complete" && h.id !== run?.id)
                  .map((h) => (
                    <option key={h.id} value={h.id}>
                      {h.project_name} · {h.revision.slice(0, 8)} ·{" "}
                      {h.id.slice(0, 6)}
                    </option>
                  ))}
              </select>
              <button
                className="primary-button"
                disabled={!before || run?.status !== "complete" || busy}
                onClick={() =>
                  attempt(async () =>
                    setComparison(
                      await api("/compare/" + before + "/" + run!.id),
                    ),
                  )
                }
              >
                <GitCompareArrows size={16} /> Compare
              </button>
            </div>
            {comparison && (
              <div className="comparison-result" role="status">
                <strong>
                  {comparison.delta_passed >= 0 ? "+" : ""}
                  {comparison.delta_passed} passing invocations
                </strong>
                <span>
                  {comparison.before.summary.passed}/
                  {comparison.before.summary.invocations} →{" "}
                  {comparison.after.summary.passed}/
                  {comparison.after.summary.invocations}
                </span>
                <small>
                  Slowest handler: {comparison.delta_max_ms > 0 ? "+" : ""}
                  {comparison.delta_max_ms} ms. Local timings vary.
                </small>
              </div>
            )}
          </div>
          <div className="history-list">
            <div className="pane-title">
              RECENT EXPERIMENTS <span>{history.length}</span>
            </div>
            {history.length === 0 ? (
              <p>No recorded experiments yet.</p>
            ) : (
              history.slice(0, 6).map((h) => (
                <button
                  key={h.id}
                  onClick={() =>
                    attempt(async () => {
                      setRun(await api<Run>("/runs/" + h.id));
                      setRowIndex(0);
                      setComparison(null);
                    })
                  }
                >
                  <span
                    className={
                      "history-dot " +
                      (h.status === "complete"
                        ? h.passed
                          ? "good"
                          : "bad"
                        : "")
                    }
                  />
                  <div>
                    <strong>{h.project_name}</strong>
                    <small>
                      {h.revision.slice(0, 8)} · {h.id.slice(0, 6)} · {h.status}
                    </small>
                  </div>
                  <ArrowRight size={17} />
                </button>
              ))
            )}
          </div>
        </section>
        <footer className="studio-footer">
          <span>faultline / experiment studio</span>
          <p>
            Measured: handler responses, brokered calls, local timing. Modeled:
            cloud architecture & cost.
            <br />
            Native IAM, autoscaling, cold starts and managed-service behavior
            need cloud validation.
          </p>
          <a href="/">
            Back to architecture <ArrowRight size={14} />
          </a>
        </footer>
      </main>
      {connect && (
        <div className="connect-backdrop">
          <section
            className="connect-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="connect-title"
          >
            <button
              className="dialog-close"
              onClick={() => setConnect(false)}
              aria-label="Close connection dialog"
            >
              <X size={20} />
            </button>
            <span className="eyebrow">A SCOPED CONNECTION</span>
            <h2 id="connect-title">Connect your backend.</h2>
            <p>
              Your code calls a name. The local broker sends the configured HTTP
              request. Credentials stay in this API process until restart.
            </p>
            <label>
              Dependency name
              <input
                value={targetName}
                onChange={(e) => setTargetName(e.target.value)}
              />
            </label>
            <label>
              Exact endpoint URL
              <input
                value={targetUrl}
                onChange={(e) => setTargetUrl(e.target.value)}
              />
            </label>
            <label>
              Allowed method
              <select
                value={targetMethod}
                onChange={(e) => setTargetMethod(e.target.value)}
              >
                {["GET", "POST", "PUT", "PATCH", "DELETE"].map((m) => (
                  <option key={m}>{m}</option>
                ))}
              </select>
            </label>
            <label>
              Bearer token · optional
              <input
                type="password"
                autoComplete="off"
                value={token}
                onChange={(e) => setToken(e.target.value)}
              />
            </label>
            <label className="checkbox">
              <input
                type="checkbox"
                checked={privateOk}
                onChange={(e) => setPrivateOk(e.target.checked)}
              />{" "}
              Allow this local or private-network endpoint
            </label>
            <label className="checkbox">
              <input
                type="checkbox"
                checked={authorized}
                onChange={(e) => setAuthorized(e.target.checked)}
              />{" "}
              I own this endpoint or have permission to test it
            </label>
            <p className="micro-copy">
              Runs send real requests during baseline and recovery. Latency
              faults also send real requests; response and timeout faults
              substitute the selected call. POST/PUT/PATCH/DELETE may change
              backend data.
            </p>
            <button
              className="primary-button full"
              disabled={busy || !authorized}
              onClick={() =>
                attempt(async () => {
                  const t = await api<Target>(
                    "/targets",
                    json({
                      name: targetName,
                      url: targetUrl,
                      method: targetMethod,
                      bearer_token: token,
                      allow_private: privateOk,
                      authorized,
                    }),
                  );
                  setTargetIds([...targetIds, t.id]);
                  setFaultTarget(t.name);
                  setToken("");
                  setConnect(false);
                  await refresh();
                  setNotice(
                    "Connected " +
                      t.name +
                      ". Requests are limited to the exact endpoint and method.",
                  );
                })
              }
            >
              Connect endpoint <ArrowRight size={16} />
            </button>
            {error && (
              <p role="alert" className="failure">
                {error}
              </p>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
function Trace({
  row,
  onSource,
}: {
  row: Invocation;
  onSource: (file?: string) => void;
}) {
  return (
    <div className="trace-detail">
      <div className="trace-heading">
        <div>
          <span className="eyebrow">
            {row.phase.toUpperCase()} / REQUEST {row.index}
          </span>
          <h3>
            {row.error
              ? "The handler failed to return."
              : `Your handler returned HTTP ${row.response?.status}.`}
          </h3>
        </div>
        <span className={row.passed ? "status good" : "status bad"}>
          {row.passed ? "PASS" : "FAIL"}
        </span>
      </div>
      <div className="checks">
        {row.checks.map((c) => (
          <span key={c.name} className={c.passed ? "success" : "failure"}>
            {c.passed ? <Check size={14} /> : <X size={14} />} {c.name}
          </span>
        ))}
      </div>
      <div className="span-list">
        {row.calls.map((c, i) => (
          <div
            key={i}
            className={"call-span " + (c.injected ? "injected" : "")}
          >
            <span className="span-rail">{i + 1}</span>
            <div>
              <strong>
                {c.method} → {c.target}
              </strong>
              <small>
                {c.injected ? `Injected ${c.fault} · ` : ""}
                {c.transport === "http"
                  ? "Actual HTTP request"
                  : c.transport === "fixture"
                    ? "Local fixture response"
                    : "Substituted dependency response"}
              </small>
              {c.source?.file ? (
                <button onClick={() => onSource(c.source?.file)}>
                  {c.source.file}:{c.source.line} <ArrowRight size={12} />
                </button>
              ) : (
                c.source?.stack && <pre>{c.source.stack}</pre>
              )}
              {c.error && <p className="failure">{c.error}</p>}
            </div>
            <div className="span-outcome">
              <strong
                className={
                  c.error || (c.status || 0) >= 400 ? "failure" : "success"
                }
              >
                {c.error ? "ERROR" : c.status}
              </strong>
              <small>{c.elapsed_ms.toFixed(1)} ms</small>
            </div>
          </div>
        ))}
      </div>
      {row.calls.length === 0 && (
        <p className="micro-copy">
          No brokered dependency calls were observed. Check the route and
          handler before attributing a failure to a dependency.
        </p>
      )}
      <div className="response-block">
        <div className="pane-title">
          {row.error ? "EXCEPTION" : "RESPONSE BODY"}
        </div>
        <pre>{row.stack || row.error || row.response?.body}</pre>
      </div>
      {row.logs.length > 0 && (
        <details>
          <summary>Handler output</summary>
          <pre>{row.logs.join("\n")}</pre>
        </details>
      )}
      <p className="trace-provenance">
        Recorded from local execution · request {row.request_id.slice(0, 12)}. A
        passing status is not proof of business correctness; add a JSON
        assertion for the behavior you require.
      </p>
    </div>
  );
}
