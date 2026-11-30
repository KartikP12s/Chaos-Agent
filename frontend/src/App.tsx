import VerifyChange from "./components/VerifyChange";
import ProjectImport from "./components/ProjectImport";
import ConnectedWorkspace from "./connected/ConnectedWorkspace";
import ScenarioChat from "./components/ScenarioChat";
import Investigation from "./components/Investigation";
import ProjectPreset from "./components/ProjectPreset";
import {canRunApplication} from "./capabilities";
import type { CodeAttachment } from "./components/CodeReplay";
import CodeLab from "./components/CodeLab";
import { lazy, Suspense } from "react";
const SpatialView = lazy(() => import("./components/SpatialView"));
import SimulationNode from "./components/SimulationNode";
import TrafficEdge from "./components/TrafficEdge";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ReactFlow,
  ReactFlowProvider,
  Background,
  Controls,
  MiniMap,
  Handle,
  Position,
  addEdge,
  applyNodeChanges,
  applyEdgeChanges,
  useReactFlow,
} from "@xyflow/react";
import type {
  Node,
  Edge,
  Connection,
  NodeChange,
  EdgeChange,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  ArrowLeft,
  ArrowRight,
  Box,
  ChevronDown,
  CircleHelp,
  Cloud,
  Database,
  Download,
  FilePlus2,
  FolderOpen,
  GitBranch,
  Layers,
  MousePointer2,
  Maximize2,
  Minimize2,
  PanelLeftClose,
  PanelRightClose,
  Link2,
  AlignHorizontalSpaceAround,
  Pause,
  Play,
  Plus,
  Radio,
  Redo2,
  Search,
  Settings2,
  Shield,
  Square,
  Trash2,
  Undo2,
  Upload,
  Waypoints,
  X,
  Zap,
} from "lucide-react";

type Service = {
  id: string;
  provider: string;
  name: string;
  family: string;
  latency: number;
  capacity: number;
  unit: string;
  rate: number;
  behavior: string;
  pricing_source: string;
  pricing_status: string;
  region: string;
  discovered?: boolean;
  inventory_only?: boolean;
  verification?: string;
  documentation?: string;
  evidence?: string;
  description?: string;
};
type DesignPattern = {
  id: string;
  name: string;
  description: string;
  documentation?: string;
  evidence: string;
  source: string;
  providers: string[];
  example: { name: string; services: unknown[]; edges: number[][]; relationships: unknown[] };
};
type Config = {
  projectArtifacts?: {role:string;files:Record<string,string>; inventoryOnly?:boolean; evidence?:string; provider?:string; documentation?:string; patterns?:string[]};
  code?: CodeAttachment;
  service: string;
  label: string;
  replicas: number;
  retries: number;
  breaker: boolean;
  capacity: number;
  rate: number;
  storage_gb: number;
  buffer_seconds: number;
  autoscale?: boolean;
  min_replicas?: number;
  max_replicas?: number;
  target_utilization?: number;
  scale_delay?: number;
  cooldown?: number;
};
type Data = Config & {
  catalog?: Service;
  state?: string;
  latency?: number;
  error?: number;
};
type N = Node<Data>;
type Reading = {
  id: string;
  state: string;
  error: number;
  latency: number;
  rps: number;
  reason: string;
  monthly: number;
};
type Result = {
  mode: string;
  frames: {
    time: number;
    nodes: Reading[];
    error: number;
    latency: number;
    monthly: number;
  }[];
  events: { time: number; node: string; message: string; state: string }[];
  baseline_monthly: number;
  affected: number;
  assumptions: string[];
};
type Board = { name: string; nodes: N[]; edges: Edge[] };
const currency = (n: number) =>
  n.toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 2,
  });
const colors: Record<string, string> = {
  AWS: "#b66b20",
  Azure: "#2674bd",
  GCP: "#458369",
};
const icons: Record<string, typeof Box> = {
  database: Database,
  nosql: Database,
  storage: Database,
  cache: Layers,
  queue: Layers,
  stream: Radio,
  gateway: Waypoints,
  loadbalancer: GitBranch,
  security: Shield,
  identity: Shield,
  function: Zap,
};
async function request(path: string, body?: unknown) {
  const r = await fetch(
    "/api/cloud" + path,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
  );
  if (!r.ok) {
    let d;
    try {
      d = await r.json();
    } catch {
      throw Error(
        "Control plane unavailable. Restart make api to load the new cloud endpoints.",
      );
    }
    throw Error(
      typeof d.detail === "string" ? d.detail : JSON.stringify(d.detail),
    );
  }
  return r.json();
}
const nodeTypes = { service: SimulationNode };
const edgeTypes = { traffic: TrafficEdge };
const presets = [
  {
    id: "elastic",
    name: "Elastic web tier",
    desc: "A load balancer, an EC2 autoscaling group, and shared data services. Watch a traffic surge turn into capacity and cost.",
    provider: "AWS",
    services: [
      "AWS:cloudfront",
      "AWS:alb",
      "AWS:ec2",
      "AWS:rds",
      "AWS:elasticache",
      "AWS:sqs",
    ],
    edges: [
      [0, 1],
      [1, 2],
      [2, 3],
      [2, 4],
      [2, 5],
    ],
  },
  {
    id: "web",
    name: "The classic web app",
    desc: "An edge, an API, and a database. Find the weakest link.",
    provider: "AWS",
    services: [
      "AWS:cloudfront",
      "AWS:alb",
      "AWS:ecs",
      "AWS:rds",
      "AWS:elasticache",
      "AWS:s3",
    ],
    edges: [
      [0, 1],
      [1, 2],
      [2, 3],
      [2, 4],
      [2, 5],
    ],
  },
  {
    id: "events",
    name: "Event-driven commerce",
    desc: "Test buffering and backpressure across an order pipeline.",
    provider: "Azure",
    services: [
      "Azure:apim",
      "Azure:functions",
      "Azure:servicebus",
      "Azure:containers",
      "Azure:cosmos",
      "Azure:blob",
    ],
    edges: [
      [0, 1],
      [1, 2],
      [2, 3],
      [3, 4],
      [3, 5],
    ],
  },
  {
    id: "data",
    name: "A real-time data platform",
    desc: "Explore ingestion failures and a slow analytics dependency.",
    provider: "GCP",
    services: [
      "GCP:gateway",
      "GCP:run",
      "GCP:pubsub",
      "GCP:functions",
      "GCP:bigquery",
      "GCP:storage",
    ],
    edges: [
      [0, 1],
      [1, 2],
      [2, 3],
      [3, 4],
      [3, 5],
    ],
  },
  {
    id: "multi",
    name: "Across cloud boundaries",
    desc: "One request path. Three providers. Shared failure modes.",
    provider: "Multi-cloud",
    services: [
      "AWS:route53",
      "GCP:lb",
      "Azure:containers",
      "AWS:rds",
      "GCP:memorystore",
      "Azure:blob",
    ],
    edges: [
      [0, 1],
      [1, 2],
      [2, 3],
      [2, 4],
      [2, 5],
    ],
  },
];
function clean(nodes: N[]): N[] {
  return nodes.map((n) => {
    const {
      service,
      label,
      replicas,
      retries,
      breaker,
      capacity,
      rate,
      storage_gb,
      buffer_seconds,
      autoscale,
      min_replicas,
      max_replicas,
      target_utilization,
      scale_delay,
      cooldown,
      code,
      projectArtifacts,
    } = n.data;
    const data = {
      service,
      label,
      replicas,
      retries,
      breaker,
      capacity,
      rate,
      storage_gb,
      buffer_seconds,
      autoscale,
      min_replicas,
      max_replicas,
      target_utilization,
      scale_delay,
      cooldown,
      code: canRunApplication(service) ? code : undefined,
      projectArtifacts,
    };
    return { ...n, data, selected: false };
  });
}
function makeNode(s: Service, id: string, x: number, y: number): N {
  return {
    id,
    type: "service",
    position: { x, y },
    data: {
      service: s.id,
      label: s.name,
      replicas: 1,
      retries: 0,
      breaker: false,
      capacity: s.capacity,
      rate: s.rate,
      storage_gb: 100,
      buffer_seconds: 8,
      ...(s.discovered ? {
        projectArtifacts: {
          role: s.description || s.name,
          files: {},
          inventoryOnly: s.inventory_only,
          evidence: s.evidence,
          provider: s.provider,
          documentation: s.documentation,
        },
      } : {}),
    },
  };
}
function Workbench() {
  const flow = useReactFlow();
  const guidedDemo = location.pathname === "/demo" || location.pathname === "/demo/";
  const [connectedMode,setConnectedMode] = useState(false);
  const [focus, setFocus] = useState(guidedDemo);
  const [libraryOpen, setLibraryOpen] = useState(true);
  const [inspectorOpen, setInspectorOpen] = useState(true);
  const [consoleOpen, setConsoleOpen] = useState(false);
  const [connectFrom, setConnectFrom] = useState<string | null>(null);
  const [connectionNotice, setConnectionNotice] = useState("");
  const [catalog, setCatalog] = useState<Service[]>([]);
  const [designPatterns, setDesignPatterns] = useState<DesignPattern[]>([]);
  const [libraryMode, setLibraryMode] = useState<"services" | "patterns">("services");
  const discoveredCount = catalog.filter(service => service.discovered).length;
  const [nodes, setNodes] = useState<N[]>([]);
  const [edges, setEdges] = useState<Edge[]>([]);
  const [name, setName] = useState("Untitled architecture");
  const [provider, setProvider] = useState("AWS");
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [modal, setModal] = useState<"templates" | "help" | "cost" | null>(
    null,
  );
  const [fault, setFault] = useState(guidedDemo ? "overload" : "outage");
  const [target, setTarget] = useState("");
  const [rps, setRps] = useState(100);
  const [duration, setDuration] = useState(30);
  const [intensity, setIntensity] = useState(0.8);
  const [injections,setInjections]=useState<any[]>([]);
  const [plan, setPlan] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [tick, setTick] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(0.5);
  const [spatial, setSpatial] = useState(false);
  const [diagnostics,setDiagnostics]=useState<Record<string,any>>({});
  const diagnosed=useRef(new Set<string>());
  const [investigationId,setInvestigationId]=useState<string|null>(null);
  const [projectOpen,setProjectOpen]=useState(false);
  const [importProjectOpen,setImportProjectOpen]=useState(false);
  const [verifyOpen,setVerifyOpen]=useState(false);
  const [codeReplay, setCodeReplay] = useState<{id:string;index:number}|null>(null);
  const [codeLab, setCodeLab] = useState(false);
  const [guided, setGuided] = useState(true);
  const lastStory = useRef("");
  const [tab, setTab] = useState("Timeline");
  const [history, setHistory] = useState<Board[]>([]);
  const [redo, setRedo] = useState<Board[]>([]);
  const [ready, setReady] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const report = useRef<Record<string, unknown>>({});
  const [saved, setSaved] = useState(true);
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setModal(null);
        setConnectFrom(null);
        setConnectionNotice("");
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);
  const frame = result?.frames[tick];
  const framePhase=(frame?.nodes[0] as any)?.phase || (tick<3?"baseline":tick<duration+3?"injection":"recovery");
  const investigationFault=injections.length?injections.map(s=>s.kind).join(", ").slice(0,100):fault;
  const [storyOffset, setStoryOffset] = useState(0);
  useEffect(()=>{
    if(!frame)return;
    for(const reading of frame.nodes){
      const node=nodes.find(n=>n.id===reading.id);
      if(!node || reading.state==='healthy' || !canRunApplication(node.data.service) || !(node.data.code || node.data.projectArtifacts) || diagnosed.current.has(node.id))continue;
      diagnosed.current.add(node.id);
      const files=node.data.projectArtifacts?.files || {[node.data.code!.name]:node.data.code!.source};
      fetch('/api/code/investigate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({files,fault:investigationFault,local_threadline:!!files['backend/app.py']})}).then(r=>{if(!r.ok)throw Error('Investigation unavailable');return r.json()}).then(report=>setDiagnostics(old=>({...old,[node.id]:report}))).catch(()=>setDiagnostics(old=>({...old,[node.id]:{error:'Investigation unavailable; open service investigation to retry.'}})));
    }
  },[frame]);

  const storyBeats = useMemo(() => {
    if (!result) return [];
    const steps=(result as any).injections || [];
    const beats: {time: number; node: string; kind: string}[] = [{time: 0, node: target, kind: "baseline"}, ...(steps.length?steps.map((s:any)=>({time:s.start,node:s.target,kind:'injection'})):[{time:3,node:target,kind:'injection'}])];
    for(const step of steps)beats.push({time:step.start+step.duration,node:step.target,kind:'recovery'});
    // Visit both callers and dependencies; direction-specific effects come from model readings.
    for (const injection of steps.length?steps:[{target,start:3}]) {
      const visited = new Set([injection.target]);
      const queue = [{id: injection.target, depth: 0}];
      for (let i = 0; i < queue.length; i++) {
        const {id, depth} = queue[i];
        for (const edge of edges) {
          if (edge.data?.architectureOnly) continue;
          const next = edge.source === id ? edge.target : edge.target === id ? edge.source : null;
          if (next && !visited.has(next)) {
            visited.add(next); queue.push({id: next, depth: depth + 1});
            beats.push({time: Math.min(injection.start + depth + 1, result.frames.length - 1), node: next, kind: "visit"});
          }
        }
      }
    }
    for (let t = 1; t < result.frames.length; t++) {
      for (const reading of result.frames[t].nodes) {
        const previous = result.frames[t - 1].nodes.find(n => n.id === reading.id);
        if (previous && (reading.state !== previous.state || (reading as any).replicas !== (previous as any).replicas || (reading as any).pending_replicas !== (previous as any).pending_replicas))
          beats.push({time: t, node: reading.id, kind: "change"});
      }
    }
    for (const node of nodes.filter(n => !n.data.projectArtifacts?.inventoryOnly)) beats.push({time: Math.min(duration + 3, result.frames.length - 1), node: node.id, kind: "recovery"});
    return beats.sort((a,b) => a.time - b.time).filter((beat, i, all) => all.findIndex(b => b.time === beat.time && b.node === beat.node) === i);
  }, [result, target, edges, nodes, duration]);
  const currentBeats = storyBeats.filter(b => b.time === tick);
  const storyBeat = currentBeats[Math.min(storyOffset, currentBeats.length - 1)] || storyBeats.filter(b => b.time <= tick).at(-1);
  const storyNode = storyBeat?.node || target;
  const nextStory = () => {
    if (storyOffset + 1 < currentBeats.length) setStoryOffset(storyOffset + 1);
    else {
      const next = storyBeats.find(b => b.time > tick);
      if (next) { setTick(next.time); setStoryOffset(0); }
      else { setTick((result?.frames.length || 1) - 1); setPlaying(false); }
    }
  };
  useEffect(() => setStoryOffset(0), [tick]);
  useEffect(() => {
    if (!result || !guided || spatial) return;
    const key = `${storyNode}:${storyBeat?.time ?? 0}`;
    if (lastStory.current === key) return;
    lastStory.current = key;
    const node = nodes.find((n) => n.id === storyNode);
    if (node)
      flow.setCenter(node.position.x + (window.innerWidth < 600 ? 140 : node.data.autoscale ? 380 : 300), node.position.y + (window.innerWidth < 600 ? -180 : 230), {
        zoom: 1,
        duration: window.matchMedia("(prefers-reduced-motion: reduce)").matches
          ? 0
          : 650,
      });
  }, [tick, result, guided, spatial, storyNode]);
  const modeledNodes = nodes.filter(n => !n.data.projectArtifacts?.inventoryOnly);
  const activeNode = nodes.find((n) => n.id === selected);
  const selectedService = catalog.find(
    (s) => s.id === activeNode?.data.service,
  );
  const snapshot = (): Board => ({ name, nodes: clean(nodes), edges });
  const checkpoint = (invalidate = true) => {
    setHistory((h) => [...h.slice(-29), snapshot()]);
    setRedo([]);
    if (invalidate) {
      setResult(null);
      setPlaying(false);
      setPlan("");
      setInjections([]);
    }
  };
  const restore = (b: Board) => {
    setInjections([]);
    setName(b.name);
    setCodeReplay(null);
    setNodes(clean(b.nodes));
    setEdges(b.edges);
    setSelected(null);
    setTarget(b.nodes.find(n => !n.data.projectArtifacts?.inventoryOnly)?.id || "");
    setResult(null);
    setPlaying(false);
  };
  const loadPreset = (p: (typeof presets)[number], items = catalog) => {
    const ns = p.services.map((id, i) => {
      const s = items.find((s) => s.id === id)!;
      const node = makeNode(
        s,
        `n${i}`,
        80 + (i < 3 ? i : 3) * 520,
        i < 3 ? 600 : 40 + (i - 3) * 560,
      );
      if (p.id === "elastic" && i === 2)
        node.data = {
          ...node.data,
          label: "EC2 autoscaling group",
          capacity: 250,
          autoscale: true,
          min_replicas: 1,
          max_replicas: 12,
          target_utilization: 0.7,
          scale_delay: 5,
          cooldown: 10,
        };
      return node;
    });
    restore({
      name: p.name,
      nodes: ns,
      edges: p.edges.map(([a, b], i) => ({
        id: `e${i}`,
        source: `n${a}`,
        target: `n${b}`,
        type: "smoothstep",
      })),
    });
    setTarget(p.id === "elastic" ? "n2" : "n3");
    setModal(null);
    setTimeout(() => flow.fitView({ padding: 0.2, duration: 400 }), 80);
  };
  useEffect(() => {
    let cancelled = false;
    request("/catalog")
      .then((d) => {
        if (cancelled) return;
        setCatalog(d.services);
        setDesignPatterns(d.patterns || []);
        if (guidedDemo) {
          loadPreset(presets.find(preset => preset.id === "elastic")!, d.services);
          setReady(true);
          return;
        }
        try {
          const value = localStorage.getItem("chaos-board-v2");
          if (value) {
            const b = JSON.parse(value);
            if (
              !Array.isArray(b.nodes) ||
              !Array.isArray(b.edges) ||
              b.nodes.some(
                (n: N) =>
                  !d.services.some((s: Service) => s.id === n.data?.service),
              )
            )
              throw Error();
            restore(b);
          } else loadPreset(presets[1], d.services);
        } catch {
          loadPreset(presets[1], d.services);
        }
        setReady(true);
      })
      .catch((e) => {
        if (!cancelled) setError(e.message);
      });
    return () => {
      cancelled = true;
    };
  }, []);
  useEffect(() => {
    if (!ready || guidedDemo) return;
    setSaved(false);
    {
      try {
        localStorage.setItem("chaos-board-v2", JSON.stringify(snapshot()));
        setSaved(true);
      } catch {
        setError("Browser storage is full. Export your board to preserve it.");
      }
    }
  }, [nodes, edges, name, ready]);
  useEffect(() => {
    if (!playing || !result) return;
    const t = setTimeout(() => {
      if (guided && storyOffset + 1 < currentBeats.length) setStoryOffset(n => n + 1);
      else if (tick >= result.frames.length - 1) setPlaying(false);
      else setTick(n => n + 1);
    }, guided && currentBeats.length ? Math.max(5500, 2500 / speed) : 1000 / speed);
    return () => clearTimeout(t);
  }, [playing, result, speed, tick, guided, storyOffset, currentBeats.length]);
  useEffect(() => {
    setResult(null);
    setPlaying(false);
  }, [fault, target, rps, duration, intensity, injections]);
  const graph = () => ({
    nodes: modeledNodes.map((n) => ({ id: n.id, ...Object.fromEntries(Object.entries(clean([n])[0].data).filter(([key])=>key!=="code" && key!=="projectArtifacts")) })),
    edges: edges.filter(e => !e.data?.architectureOnly).map((e) => ({ source: e.source, target: e.target })),
    target: modeledNodes.some(n => n.id === target) ? target : modeledNodes[0]?.id,
    fault,
    injections,
    rps,
    duration,
    intensity,
  });
  const add = (s: Service, pos?: { x: number; y: number }) => {
    checkpoint();
    const id = crypto.randomUUID();
    const n = makeNode(s, id, 0, 0);
    n.position =
      pos ||
      flow.screenToFlowPosition({ x: innerWidth / 2, y: innerHeight / 2 });
    setNodes((ns) => [...ns, n]);
    setSelected(id);
    if (!target && !n.data.projectArtifacts?.inventoryOnly) setTarget(id);
  };
  const update = (changes: Partial<Config>) => {
    checkpoint();
    setNodes((ns) =>
      ns.map((n) =>
        n.id === selected ? { ...n, data: { ...n.data, ...changes } } : n,
      ),
    );
  };
  const undo = () => {
    const b = history.at(-1);
    if (!b) return;
    setRedo((r) => [...r, snapshot()]);
    setHistory((h) => h.slice(0, -1));
    restore(b);
  };
  const redoAction = () => {
    const b = redo.at(-1);
    if (!b) return;
    setHistory((h) => [...h, snapshot()]);
    setRedo((r) => r.slice(0, -1));
    restore(b);
  };
  const run = async () => {
    diagnosed.current.clear();setDiagnostics({});
    setCodeReplay(null);
    setBusy(true);
    setError("");
    try {
      const input = { architecture: snapshot(), scenario: graph() };
      const r = await request("/simulate", input.scenario);
      report.current = input;
      lastStory.current = "";
      setResult(r);
      setFocus(true);
      setConsoleOpen(false);
      setTimeout(() => {
        const n = nodes.find((n) => n.id === target);
        if (guided && n)
          flow.setCenter(n.position.x + (window.innerWidth < 600 ? 140 : n.data.autoscale ? 380 : 300), n.position.y + (window.innerWidth < 600 ? -180 : 230), {
            zoom: 1,
            duration: 400,
          });
        else flow.fitView({ padding: 0.16, duration: 400 });
      }, 100);
      setTick(0);
      setPlaying(true);
      setTab("Timeline");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const download = (data: unknown, filename: string) => {
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
    );
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  const importBoard = async (f: File) => {
    try {
      if (f.size > 1000000) throw Error("Board must be under 1 MB");
      const b = JSON.parse(await f.text());
      if (
        typeof b.name !== "string" ||
        !Array.isArray(b.nodes) ||
        !Array.isArray(b.edges) ||
        b.nodes.length > 100 ||
        b.edges.length > 300
      )
        throw Error("Invalid board format");
      if (
        b.nodes.some(
          (n: N) =>
            !catalog.some((s) => s.id === n.data?.service) ||
            !Number.isFinite(n.position?.x) ||
            !Number.isFinite(n.position?.y),
        )
      )
        throw Error("Unknown service or invalid node position");
      if (!b.nodes.length && b.edges.length)
        throw Error("Empty boards cannot have connections");
      const modeled = b.nodes.filter((n: N) => !n.data.projectArtifacts?.inventoryOnly);
      if (modeled.length)
        await request("/simulate", {
          ...graph(),
          nodes: modeled.map((n: N) => ({ id: n.id, ...Object.fromEntries(Object.entries(clean([n])[0].data).filter(([key])=>key!=="code" && key!=="projectArtifacts")) })),
          edges: b.edges.filter((e: Edge) => !e.data?.architectureOnly).map((e: Edge) => ({
            source: e.source,
            target: e.target,
          })),
          target: modeled[0]?.id,
        });
      checkpoint();
      restore(b);
      setTimeout(() => flow.fitView(), 50);
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const connect = (source: string, targetId: string) => {
    if (source === targetId) {
      setConnectionNotice("Choose a different service as the dependency.");
      return;
    }
    if (nodes.some(n => (n.id === source || n.id === targetId) && n.data.projectArtifacts?.inventoryOnly)) {
      if (!edges.some(edge => edge.source === source && edge.target === targetId)) {
        checkpoint();
        setEdges(current => addEdge({
          id: crypto.randomUUID(), source, target: targetId,
          data: { architectureOnly: true, kind: "user-declared", evidence: "Connection added on the canvas" },
        }, current));
      }
      setConnectionNotice("Architecture connection added. Dashed links carry no simulated traffic.");
      setConnectFrom(null);
      return;
    }
    if (edges.some((e) => !e.data?.architectureOnly && e.source === source && e.target === targetId)) {
      setConnectionNotice("These services are already connected.");
      return;
    }
    const reachable = (id: string, seen = new Set<string>()): boolean => {
      if (id === source) return true;
      if (seen.has(id)) return false;
      seen.add(id);
      return edges
        .filter((e) => e.source === id && !e.data?.architectureOnly)
        .some((e) => reachable(e.target, seen));
    };
    if (reachable(targetId)) {
      setConnectionNotice(
        "That would create a cycle. Choose a different dependency.",
      );
      return;
    }
    checkpoint();
    setEdges((es) =>
      addEdge(
        { id: crypto.randomUUID(), source, target: targetId, type: "traffic" },
        es,
      ),
    );
    setConnectFrom(null);
    setConnectionNotice("Connection added. Caller → dependency.");
  };
  const baselineFor = (n: N) => {
    const unit = catalog.find((s) => s.id === n.data.service)?.unit;
    return (
      n.data.rate *
      (unit === "instance-hour"
        ? 730 * n.data.replicas
        : unit === "million requests"
          ? (rps * 730 * 3600) / 1e6
          : n.data.storage_gb)
    );
  };
  const arrange = () => {
    checkpoint(false);
    const depths = new Map<string, number>();
    const visit = (id: string, path = new Set<string>()): number => {
      if (path.has(id)) return 0;
      if (depths.has(id)) return depths.get(id)!;
      const next = new Set(path).add(id);
      const parents = edges.filter((e) => e.target === id);
      const depth = parents.length
        ? Math.max(...parents.map((e) => visit(e.source, next))) + 1
        : 0;
      depths.set(id, depth);
      return depth;
    };
    const rows = new Map<number, number>();
    setNodes((ns) =>
      ns.map((n) => {
        const depth = visit(n.id);
        const row = rows.get(depth) || 0;
        rows.set(depth, row + 1);
        return { ...n, position: { x: 80 + depth * 520, y: 60 + row * 650 } };
      }),
    );
    setTimeout(() => flow.fitView({ padding: 0.15, duration: 400 }), 100);
  };
  const acceptLibrary = (library: { services: Service[]; patterns: DesignPattern[]; added: string[] }) => {
    setCatalog(current => Array.from(new Map(
      [...current, ...library.services].map(service => [service.id, service]),
    ).values()));
    setDesignPatterns(library.patterns);
    if (library.added.length) {
      setLibraryMode("services");
      setProvider("Discovered");
      setSearch("");
    }
  };

  const placeProject = (project: any, replace: boolean) => {
    const manifest = project.manifest;
    const relationList: {source:number;target:number;modeled:boolean;evidence:string;kind?:string}[] =
      manifest.relationships || [];
    const forward: number[][] = manifest.edges;
    const layoutEdges = forward.length
      ? forward
      : relationList.map(link => [link.source, link.target]);
    if (!replace && (nodes.length + manifest.services.length > 100 || edges.length + forward.length + relationList.filter(link => !link.modeled).length > 300)) {
      setError("This board is at its service or connection limit. Open a new board to add the example.");
      return;
    }
    checkpoint();
    const prefix = replace ? "threadline" : crypto.randomUUID();
    const nodeId = (i: number) => `${prefix}-${i}`;
    const originX = replace ? 80 : Math.max(80, ...nodes.map(n => n.position.x + 480));
    const depths = new Map<number, number>();
    const rows = new Map<number, number>();
    const depthFor = (index: number, seen = new Set<number>()): number => {
      if (seen.has(index)) return 0;
      const cached = depths.get(index);
      if (cached !== undefined) return cached;
      const upstream = layoutEdges.filter(([, target]) => target === index);
      const next = new Set(seen).add(index);
      const depth = upstream.length
        ? 1 + Math.max(...upstream.map(([source]) => depthFor(source, next)))
        : 0;
      depths.set(index, depth);
      return depth;
    };
    const importedNodes: N[] = manifest.services.map((s: any, i: number) => {
      const matching = catalog.find(c => c.id === s.service);
      const service = matching || catalog.find(c => c.id === "Local:declared-resource")!;
      const depth = depthFor(i);
      const row = rows.get(depth) || 0;
      rows.set(depth, row + 1);
      const node = makeNode(service, nodeId(i), originX + depth * 480, 70 + row * 460);
      if (s.autoscaling) Object.assign(node.data, s.autoscaling, { autoscale: true });
      if (s.label) node.data.label = s.label;
      const attached = canRunApplication(service.id)
        ? s.files
        : s.files.filter((file: string) => file.endsWith(".sql") &&
          ["AWS:rds", "Azure:sql", "GCP:sql", "Local:postgres", "Local:mysql"].includes(service.id));
      node.data.projectArtifacts = {
        role: s.role, files: Object.fromEntries(attached.map((file: string) => [file, project.files[file]])),
        inventoryOnly: s.review_only || service.inventory_only || !matching,
        evidence: s.evidence, provider: s.provider || service.provider,
        documentation: service.documentation, patterns: s.patterns,
      };
      return node;
    });
    const importedEdges: Edge[] = forward.map(([a, b]) => ({
      id: `${prefix}-${a}-${b}`, source: nodeId(a), target: nodeId(b),
    }));
    for (const link of relationList) {
      if (link.modeled || importedEdges.length >= 300) continue;
      importedEdges.push({
        id: `${prefix}-architecture-${link.source}-${link.target}`,
        source: nodeId(link.source), target: nodeId(link.target),
        data: { architectureOnly: true, evidence: link.evidence, kind: link.kind || "configuration" },
      });
    }
    if (replace) {
      restore({ name: manifest.name, nodes: importedNodes, edges: importedEdges });
      setProjectOpen(false);
      setImportProjectOpen(false);
    } else {
      setNodes(current => [...current, ...importedNodes]);
      setEdges(current => [...current, ...importedEdges]);
      if (!target) setTarget(importedNodes.find(node => !node.data.projectArtifacts?.inventoryOnly)?.id || "");
    }
    setTimeout(() => flow.fitView({ padding: .15 }), 100);
  };
  const loadClothingProject = (project: any) => placeProject(project, true);
  const focusCode = (id:string) => {
    const n=nodes.find(n=>n.id===id);if(n) flow.setCenter(n.position.x+(window.innerWidth<600?140:n.data.autoscale?380:300),n.position.y+(window.innerWidth<600?-180:230),{zoom:1,duration:450});
  };
  const saveCode = (id:string,code:CodeAttachment,replay:boolean) => {
    if(!canRunApplication(nodes.find(n=>n.id===id)?.data.service || "")){setError("This service does not accept application code.");return;}
    checkpoint();setResult(null);setPlaying(false);setSpatial(false);
    setNodes(ns=>ns.map(n=>n.id===id?{...n,data:{...n.data,code}}:n));
    setSelected(id);setCodeLab(false);setCodeReplay(replay?{id,index:0}:null);
    if(replay){setFocus(true);setTimeout(()=>focusCode(id),120)}
  };
  const displayed = nodes.map((n) => ({
    ...n,
    data: {
      ...n.data,
      catalog: catalog.find((s) => s.id === n.data.service),
      ...frame?.nodes.find((v) => v.id === n.id),
      ...(codeReplay?.id===n.id && n.data.code?.recording ? {
        state:n.data.code.recording.rows[codeReplay.index]?.outcome==='raised'?'failed':undefined,
        executionOutcome:n.data.code.recording.rows[codeReplay.index]?.outcome==='raised'?'EXCEPTION':'RETURNED',
      }:{}),
      baselineMonthly: injections.length ? result?.frames[0].nodes.find(v=>v.id===n.id)?.monthly ?? baselineFor(n) : baselineFor(n),
      diagnostic: diagnostics[n.id],
      investigate: canRunApplication(n.data.service) && (n.data.code || n.data.projectArtifacts) ? ()=>setInvestigationId(n.id) : undefined,
      openProject: n.data.projectArtifacts?.evidence ? undefined : () => setProjectOpen(true),
      openCode: () => {setSelected(n.id);setCodeLab(true)},
      codeReplay: codeReplay?.id===n.id && n.data.code?.recording ? {
        attachment:n.data.code,index:codeReplay.index,
        previous:()=>setCodeReplay(r=>r?{...r,index:Math.max(0,r.index-1)}:null),
        next:()=>setCodeReplay(r=>r?{...r,index:Math.min(n.data.code!.recording!.rows.length-1,r.index+1)}:null),
        close:()=>setCodeReplay(null),
      }:undefined,
      configuredReplicas: n.data.replicas,
      playing,
      speed,
      fault: (frame?.nodes.find(v=>v.id===n.id) as any)?.visual_fault || fault,
      tick,
      story: result && guided && !spatial && n.id === storyNode ? {
        kind: storyBeat?.kind, recoveryAt: injections.find(s=>s.target===n.id)?.start + injections.find(s=>s.target===n.id)?.duration || duration + 3, baselineUntil: Math.min(...injections.map(s=>s.start),3+(injections.length?120:0)),
        number: storyBeat ? storyBeats.indexOf(storyBeat) + 1 : 1, total: storyBeats.length,
        faultName: (frame?.nodes.find((v)=>v.id===n.id) as any)?.mechanism_labels?.join(" + ") || ({overload: "Traffic surge", outage: "Availability loss", latency: "Added latency", throttle: "Rate limiting"} as Record<string,string>)[fault] || fault,
        toggle: () => setPlaying(p => !p), next: nextStory,
        last: !storyBeats.some(b => b.time > tick) && storyOffset >= currentBeats.length - 1,
      } : undefined,
      entry: !edges.some((e) => e.target === n.id && !e.data?.architectureOnly),
      connecting: connectFrom === n.id,
      startConnect: () => {
        setConnectFrom(connectFrom === n.id ? null : n.id);
        setConnectionNotice("");
      },
    },
    zIndex: codeReplay?.id===n.id || (result && guided && n.id === storyNode) ? 1000 : 0,
    selected: n.id === selected || (!!result && guided && n.id === storyNode),
  }));
  const shownEdges = edges.map((e) => {
    if (e.data?.architectureOnly) return {
      ...e, type: "default", animated: false,
      label: String(e.data.kind || "configuration"),
      ariaLabel: String(e.data.evidence || "Declared configuration connection"),
      style: {stroke: "#687a94", strokeDasharray: "6 5", strokeWidth: 1.5},
    };
    const dep = frame?.nodes.find((n) => n.id === e.target);
    const bad = dep && dep.state !== "healthy";
    const previousSource=frame?.nodes.find(n=>n.id===e.source) as any;
    let edgeRps=previousSource?.forward_rps ?? rps;
    let baselineRps=rps;
    for(const step of injections){if(step.kind==='cache_expiry'&&step.origin===e.target&&(e.source===step.target||edges.some(link=>link.source===e.source&&link.target===step.target))){edgeRps*=1-((frame?.nodes.find(n=>n.id===step.target) as any)?.cache_hit_rate??step.baseline_hit_rate);baselineRps*=1-step.baseline_hit_rate;}}
    return {
      ...e,
      type: "traffic",
      animated: false,
      data: {
        running: !!frame,
        playing,
        fault: (dep as any)?.visual_fault || fault,
        paused: !!frame && edgeRps<=0,
        bad: !!bad,
        speed,
        surge:
          edgeRps > baselineRps * 1.2,
      },
      style: {
        stroke: dep?.state === "failed" ? "#dc2626" : bad ? "#b77900" : "#15803d",
        strokeWidth: bad ? 2.5 : 1.5,
      },
      className: bad ? "impact-edge" : "",
    };
  });
  const estimate = nodes.reduce((a, n) => {
    const unit = catalog.find((s) => s.id === n.data.service)?.unit;
    return (
      a +
      n.data.rate *
        (unit === "instance-hour"
          ? 730 * n.data.replicas
          : unit === "million requests"
            ? (rps * 730 * 3600) / 1e6
            : n.data.storage_gb)
    );
  }, 0);
  const filtered = catalog.filter(
    (s) =>
      (provider === "Discovered" ? s.discovered : s.provider === provider) &&
      `${s.name} ${s.family}`.toLowerCase().includes(search.toLowerCase()),
  );
  if(connectedMode) return <ConnectedWorkspace onExit={()=>setConnectedMode(false)}/>;
  return (
    <div
      className={`workbench ${focus ? "focus-mode" : ""} ${!libraryOpen ? "library-hidden" : ""} ${!inspectorOpen ? "inspector-hidden" : ""} ${consoleOpen ? "console-open" : "console-collapsed"}`}
    >
      <header className="appbar">
        <a className="wordmark" href="/">
          <span>
            <Waypoints size={21} />
          </span>
          faultline<span className="beta">LAB</span>
        </a>
        <span className="header-divider" />
        <div className="board-name">
          <input
            aria-label="Architecture name"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <small>
            <i />
            {guidedDemo ? "Guided simulation" : saved ? "Saved on this browser" : "Saving…"}
          </small>
        </div>
        {guidedDemo ? <div className="header-actions demo-header-actions">
          {result && <a className="demo-reset" href="/demo">Reset demo</a>}
          <a className="studio-entry" href="/">Open full workspace <ArrowRight size={15} /></a>
        </div> : <div className="header-actions">
          <button
            aria-label="Toggle service library"
            aria-pressed={libraryOpen && !focus}
            onClick={() => {
              setFocus(false);
              setLibraryOpen(!libraryOpen);
            }}
          >
            <PanelLeftClose size={17} />
          </button>
          <button
            aria-label="Toggle experiment panel"
            aria-pressed={inspectorOpen && !focus}
            onClick={() => {
              setFocus(false);
              setInspectorOpen(!inspectorOpen);
            }}
          >
            <PanelRightClose size={17} />
          </button>
          <button
            aria-label={focus ? "Exit canvas focus" : "Expand canvas"}
            onClick={() => {
              setFocus(!focus);
              setTimeout(
                () => flow.fitView({ duration: 300, padding: 0.15 }),
                100,
              );
            }}
          >
            {focus ? <Minimize2 size={17} /> : <Maximize2 size={17} />}
            <span>{focus ? "Exit focus" : "Focus"}</span>
          </button>
          <button className="connected-entry" onClick={()=>{setPlaying(false);setConnectedMode(true);}}>Connected system</button>
          <button onClick={() => setModal("help")} title="Help">
            <CircleHelp size={17} />
          </button>
          <button
            onClick={() => file.current?.click()}
            title="Import architecture"
          >
            <Upload size={16} />
          </button>
          <button onClick={() => download(snapshot(), "architecture.json")}>
            <Download size={15} />
            Export
          </button>
          <button onClick={() => setImportProjectOpen(true)}>Import project</button>
          <button onClick={() => setVerifyOpen(true)}>Verify change</button>
          <button onClick={() => setProjectOpen(true)}>Clothing store</button>
          <button onClick={() => setCodeLab(true)}>Code lab</button>
          <a href="/studio" className="studio-entry">Experiment studio ↗</a>
          <button className="dark" onClick={() => setModal("templates")}>
            <Layers size={15} />
            Templates
          </button>
        </div>}
      </header>
      <aside className="library">
        <div className="library-heading">
          <div>
            <span className="overline">YOUR BUILDING BLOCKS</span>
            <h2>Service library</h2>
          </div>
          <span className="count">{libraryMode === "patterns" ? designPatterns.length : catalog.filter(s => s.id !== "Local:declared-resource").length}</span>
        </div>
        <div className="provider-tabs library-mode-tabs">
          <button className={libraryMode === "services" ? "active" : ""} onClick={() => setLibraryMode("services")}>Services</button>
          <button className={libraryMode === "patterns" ? "active" : ""} onClick={() => setLibraryMode("patterns")}>Design patterns</button>
        </div>
        {libraryMode === "services" ? <>
        <p className="library-intro">
          Drag a service onto the canvas.
          <br />
          Connect it. Then challenge it.
        </p>
        <div className="provider-tabs">
          {["AWS", "Azure", "GCP", ...(discoveredCount ? ["Discovered"] : [])].map((p) => (
            <button
              key={p}
              className={p === provider ? "active" : ""}
              onClick={() => setProvider(p)}
            >
              {p === "AWS" ? "aws" : p === "GCP" ? "Google" : p}
            </button>
          ))}
        </div>
        <div className="searchbox">
          <Search size={14} />
          <input
            placeholder="Find a service…"
            aria-label="Search services"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <kbd>⌕</kbd>
        </div>
        <div className="library-scroll">
          {Array.from(new Set(filtered.map((s) => s.family))).map((f) => (
            <section className="service-group" key={f}>
              <h3>
                {f}
                <span>{filtered.filter((s) => s.family === f).length}</span>
              </h3>
              {filtered
                .filter((s) => s.family === f)
                .map((s) => {
                  const Icon = icons[s.family] || Box;
                  return (
                    <button
                      key={s.id}
                      className="service-item"
                      draggable
                      onDragStart={(e) => {
                        e.dataTransfer.setData(
                          "application/cloud-service",
                          s.id,
                        );
                        e.dataTransfer.effectAllowed = "copy";
                      }}
                      onClick={() => add(s)}
                      title={`Add ${s.name}`}
                    >
                      <span
                        className="palette-icon"
                        style={{ color: colors[s.provider] }}
                      >
                        <Icon size={17} />
                      </span>
                      <span>
                        {s.name}
                        <small>
                          {s.inventory_only
                            ? s.verification === "documented-resource" ? "Documented · architecture only" : "Detected · architecture only"
                            : s.discovered ? "Documented · simulation model" : `${s.family} · ${s.latency} ms model`}
                        </small>
                      </span>
                      <Plus size={12} />
                    </button>
                  );
                })}
            </section>
          ))}
          {!filtered.length && <p className="empty">No matching services.</p>}
        </div>
        </> : (
          <div className="library-scroll library-patterns">
            {!designPatterns.length && <p className="empty">Import a repository to discover design patterns.</p>}
            {designPatterns.map(pattern => (
              <article className="library-pattern" key={pattern.id}>
                <h3>{pattern.name}</h3>
                <p>{pattern.description}</p>
                <small>{pattern.providers.join(" · ")}</small>
                <details><summary>Source evidence</summary><p>{pattern.source} · {pattern.evidence}</p></details>
                {pattern.documentation && <p><a href={pattern.documentation} target="_blank" rel="noreferrer">Design reference ↗</a></p>}
                <button onClick={() => placeProject({ manifest: pattern.example, files: {} }, false)}>
                  <Plus size={13} /> Add example
                </button>
              </article>
            ))}
          </div>
        )}
        <div className="library-bottom">
          <Shield size={17} />
          <div>
            Real ideas. No cloud bill.
            <small>Nothing is provisioned or deployed.</small>
          </div>
        </div>
      </aside>
      <section className="canvas-column">
        <div className="canvas-topline">
          <span>
            <span className="canvas-dot" /> Architecture canvas <b>/</b>{" "}
            {nodes.length} services · {edges.length} connections
          </span>
          <button
            onClick={() => {
              checkpoint();
              restore({ name: "Untitled architecture", nodes: [], edges: [] });
            }}
          >
            <FilePlus2 size={13} />
            New board
          </button>
        </div>
        <div
          className="canvas"
          onDragOver={(e) => {
            e.preventDefault();
            e.dataTransfer.dropEffect = "copy";
          }}
          onDrop={(e) => {
            e.preventDefault();
            const s = catalog.find(
              (s) =>
                s.id === e.dataTransfer.getData("application/cloud-service"),
            );
            if (s)
              add(s, flow.screenToFlowPosition({ x: e.clientX, y: e.clientY }));
          }}
        >
          <ReactFlow
            nodes={displayed}
            edges={shownEdges}
            nodeTypes={nodeTypes}
            edgeTypes={edgeTypes}
            connectionRadius={40}
            connectOnClick
            onNodesChange={(c: NodeChange<N>[]) => {
              if (c.some((x) => x.type === "remove")) checkpoint();
              setNodes((ns) => applyNodeChanges(c, ns));
            }}
            onEdgesChange={(c: EdgeChange[]) => {
              if (c.some((x) => x.type === "remove")) checkpoint();
              setEdges((es) => applyEdgeChanges(c, es));
            }}
            onNodesDelete={(deleted) => {
              const ids = new Set(deleted.map((n) => n.id));
              setEdges((es) =>
                es.filter((e) => !ids.has(e.source) && !ids.has(e.target)),
              );
              if (ids.has(target))
                setTarget(modeledNodes.find((n) => !ids.has(n.id))?.id || "");
            }}
            onNodeDragStart={() => checkpoint(false)}
            onNodeClick={(_, n) => {
              if (connectFrom) {
                connect(connectFrom, n.id);
              } else setSelected(n.id);
            }}
            onPaneClick={() => setSelected(null)}
            onConnect={(c: Connection) => {
              connect(c.source, c.target);
            }}
            fitView
            minZoom={0.15}
            maxZoom={2}
            deleteKeyCode={["Backspace", "Delete"]}
            selectionOnDrag
            panOnDrag={[1, 2]}
          >
            <Background gap={22} size={1} color="#d4d8d4" />
            <Controls showInteractive={false} />
            <MiniMap
              style={{ width: 110, height: 70 }}
              nodeColor={(n) =>
                colors[(n.data.catalog as Service)?.provider] || "#b5c5c0"
              }
              maskColor="#f5f6f2aa"
              pannable
              zoomable
            />
          </ReactFlow>
          {(connectFrom || connectionNotice) && (
            <div className="connection-guide" role="status">
              <Link2 size={16} />
              <span>
                {connectFrom
                  ? `Connecting from ${nodes.find((n) => n.id === connectFrom)?.data.label}. Click any destination service card.`
                  : connectionNotice}
              </span>
              {connectFrom && (
                <select
                  aria-label="Destination service"
                  value=""
                  onChange={(e) => {
                    if (e.target.value) connect(connectFrom, e.target.value);
                  }}
                >
                  <option value="">Choose destination…</option>
                  {nodes
                    .filter((n) => n.id !== connectFrom)
                    .map((n) => (
                      <option key={n.id} value={n.id}>
                        {n.data.label}
                      </option>
                    ))}
                </select>
              )}
              {connectFrom && connectionNotice && (
                <strong>{connectionNotice}</strong>
              )}
              <button
                aria-label="Dismiss connection guidance"
                onClick={() => {
                  setConnectFrom(null);
                  setConnectionNotice("");
                }}
              >
                <X size={15} />
              </button>
            </div>
          )}
          {spatial && (
            <Suspense
              fallback={
                <div className="spatial-fallback">
                  Loading spatial observatory…
                </div>
              }
            >
              <SpatialView nodes={displayed} edges={edges} />
            </Suspense>
          )}
          <div className="canvas-tools">
            <button
              title="Toggle spatial view"
              onClick={() => {
                setPlaying(false);
                setSpatial(!spatial);
              }}
            >
              {spatial ? "Canvas" : "3D"}
            </button>
            <button
              title="Select and move nodes"
              onClick={() => setConnectFrom(null)}
            >
              <MousePointer2 size={17} />
            </button>
            <button title="Auto arrange services" onClick={arrange}>
              <AlignHorizontalSpaceAround size={17} />
            </button>
            <span />
            <button onClick={undo} disabled={!history.length} title="Undo">
              <Undo2 size={16} />
            </button>
            <button onClick={redoAction} disabled={!redo.length} title="Redo">
              <Redo2 size={16} />
            </button>
            <span />
            <button
              title="Fit architecture"
              onClick={() => flow.fitView({ duration: 300, padding: 0.2 })}
            >
              <Layers size={17} />
            </button>
          </div>
          {guidedDemo && ready && !result && (
            <section className="demo-intro" aria-labelledby="demo-heading">
              <div>
                <h1 id="demo-heading">What happens when traffic spikes?</h1>
                <p>Watch requests reach the EC2 fleet before new instances are ready. Step through the failures, scale-out, and recovery.</p>
              </div>
              <button className="dark" disabled={busy} onClick={run}>
                <Play size={15} /> {busy ? "Preparing playback…" : "Run guided demo"}
              </button>
            </section>
          )}
          {nodes.length === 0 && (
            <div className="canvas-empty">
              <GitBranch size={40} />
              <h2>A system starts with a connection.</h2>
              <p>Add a service from the library, or borrow a starting point.</p>
              <button className="dark" onClick={() => setModal("templates")}>
                Explore templates <ArrowRight size={16} />
              </button>
            </div>
          )}
          <div className="canvas-caption">
            CALLER <ArrowRight size={12} /> DEPENDENCY{" "}
            <span>· Failures travel back to callers{edges.some(e => e.data?.architectureOnly) && " · Dashed: declared configuration"}</span>
          </div>
          {frame && (
            <div className="frame-badge">
              <span className={playing ? "pulsing" : ""} /> t + {frame.time}s{" "}
              <b>
                {framePhase === "baseline"
                  ? "BASELINE"
                  : framePhase === "injection"
                    ? "FAULT ACTIVE"
                    : "RECOVERY"}
              </b>
            </div>
          )}
        </div>
        {frame && <div className="stage-director compact-stage" aria-label="Simulation phase">
          <span className="stage-index">{String(frame.time).padStart(2, "0")}</span>
          <span>{framePhase === "baseline" ? "Baseline" : framePhase === "injection" ? "Fault active" : "Recovery"}</span>
          <div className="status-legend"><span>✓ Healthy</span><span>△ Degraded</span><span>✕ Failing</span></div>
        </div>}
        <div className="playback">
          <label className="check follow-story">
            <input
              type="checkbox"
              checked={guided}
              onChange={(e) => {
                lastStory.current = "";
                setGuided(e.target.checked);
              }}
            />
            Follow story
          </label>
          <button
            className="play-circle"
            disabled={!result}
            onClick={() => {
              if (tick === (result?.frames.length || 0) - 1) setTick(0);
              setPlaying(!playing);
            }}
          >
            {playing ? <Pause size={14} /> : <Play size={14} />}
          </button>
          <button
            aria-label="Previous simulation step"
            disabled={!result || tick === 0}
            onClick={() => {
              setPlaying(false);
              setTick((t) => Math.max(0, t - 1));
            }}
          >
            <ArrowLeft size={15} />
          </button>
          <button
            aria-label="Next simulation step"
            disabled={!result || tick === (result?.frames.length || 1) - 1}
            onClick={() => {
              setPlaying(false);
              setTick((t) => Math.min((result?.frames.length || 1) - 1, t + 1));
            }}
          >
            <ArrowRight size={15} />
          </button>
          <span className="playback-time">
            {tick.toString().padStart(2, "0")}s{" "}
            <small>
              / {result ? result.frames.length - 1 : duration + 10}s
            </small>
          </span>
          <input
            aria-label="Simulation timeline"
            type="range"
            min={0}
            max={result ? result.frames.length - 1 : duration + 10}
            value={tick}
            disabled={!result}
            onChange={(e) => {
              setTick(+e.target.value);
              setPlaying(false);
            }}
          />
          <select
            aria-label="Playback speed"
            value={speed}
            onChange={(e) => setSpeed(+e.target.value)}
          >
            <option value={0.25}>0.25× · study</option>
            <option value={0.5}>0.5× · guided</option>
            <option value={1}>1×</option>
            <option value={2}>2×</option>
            <option value={4}>4×</option>
          </select>
          <button
            title="Stop and rewind"
            disabled={!result}
            onClick={() => {
              setPlaying(false);
              setTick(0);
            }}
          >
            <Square size={13} />
          </button>
        </div>
        <section className="console">
          <div className="console-tabs">
            <button
              className="console-toggle"
              aria-label={consoleOpen ? "Collapse results" : "Expand results"}
              onClick={() => setConsoleOpen(!consoleOpen)}
            >
              <ChevronDown
                size={14}
                style={{ transform: consoleOpen ? "none" : "rotate(180deg)" }}
              />
            </button>
            {["Timeline", "Impact", "Assumptions"].map((t) => (
              <button
                className={tab === t ? "active" : ""}
                onClick={() => {
                  setTab(t);
                  setConsoleOpen(true);
                }}
                key={t}
              >
                {t}
              </button>
            ))}
            <span>MODEL OUTPUT · NOT PRODUCTION TELEMETRY</span>
            {result && (
              <button
                title="Download simulation results"
                onClick={() =>
                  download(
                    { ...report.current, result },
                    "simulation-report.json",
                  )
                }
              >
                <Download size={14} />
              </button>
            )}
          </div>
          {tab === "Timeline" ? (
            <div className="event-list">
              {!result ? (
                <div className="console-empty">
                  <Radio size={22} />
                  <div>
                    <strong>Waiting for the first experiment</strong>
                    <p>
                      Your fault, its propagation, and the recovery will appear
                      here.
                    </p>
                  </div>
                  <span>01 → 02 → 03</span>
                </div>
              ) : (
                <>
                  {result.events
                    .filter((e) => e.time <= tick)
                    .map((e, i) => (
                      <div className="event" key={i}>
                        <time>+{e.time}s</time>
                        <span className={`event-dot ${e.state}`} />
                        <strong>
                          {nodes.find((n) => n.id === e.node)?.data.label}
                        </strong>
                        <span>{e.message}</span>
                      </div>
                    ))}
                  {tick < 3 && (
                    <div className="event">
                      <time>+0s</time>
                      <span className="event-dot" />
                      <strong>Baseline</strong>
                      <span>
                        Steady-state model initialized for {nodes.length}{" "}
                        services.
                      </span>
                    </div>
                  )}
                  {tick >= duration + 3 && (
                    <div className="event">
                      <time>+{duration + 3}s</time>
                      <span className="event-dot" />
                      <strong>Fault removed</strong>
                      <span>
                        Evaluate recovery against configured capacity; overload
                        can persist.
                      </span>
                    </div>
                  )}
                </>
              )}
            </div>
          ) : tab === "Impact" ? (
            <div className="impact-grid">
              <div>
                <small>Root request error rate</small>
                <strong>
                  {frame ? (frame.error * 100).toFixed(1) : "—"}
                  <em>%</em>
                </strong>
              </div>
              <div>
                <small>Modeled path latency</small>
                <strong>
                  {frame ? Math.round(frame.latency) : "—"}
                  <em>ms</em>
                </strong>
              </div>
              <div>
                <small>Affected services over run</small>
                <strong>
                  {result?.affected ?? "—"}
                  <em>/ {nodes.length}</em>
                </strong>
              </div>
              <div>
                <small>Monthly run-rate at this load</small>
                <strong className="money">
                  {currency(frame?.monthly || estimate)}
                </strong>
              </div>
            </div>
          ) : (
            <div className="assumptions">
              {(
                result?.assumptions || [
                  "Educational dependency model, not an emulator of provider APIs or SLAs.",
                  "Rates are editable scenario assumptions except explicitly marked reference rates. Open the cost sheet for units and official sources.",
                  "The agent proposes an experiment. The deterministic model executes it; cloud resources are never provisioned.",
                ]
              ).map((a) => (
                <p key={a}>{a}</p>
              ))}
            </div>
          )}
        </section>
      </section>
      <aside className="inspector">
        <div className="inspector-heading">
          <span className="overline">EXPERIMENT DESIGN</span>
          <h2>What could go wrong?</h2>
          <p>Small failures. Useful answers.</p>
        </div>
        {error && (
          <div className="error-banner" role="alert">
            {error}
            <button onClick={() => setError("")}>
              <X size={13} />
            </button>
          </div>
        )}
        <div className="inspector-scroll">
          {activeNode && selectedService && !activeNode.data.projectArtifacts?.inventoryOnly && (
            <section className="node-editor">
              <div className="section-label">
                <span>SELECTED SERVICE</span>
                <button
                  aria-label="Delete selected service"
                  onClick={() => {
                    checkpoint();
                    setNodes((ns) => ns.filter((n) => n.id !== selected));
                    setEdges((es) =>
                      es.filter(
                        (e) => e.source !== selected && e.target !== selected,
                      ),
                    );
                    if (target === selected)
                      setTarget(modeledNodes.find((n) => n.id !== selected)?.id || "");
                    setSelected(null);
                  }}
                >
                  <Trash2 size={14} />
                </button>
              </div>
              <input
                className="label-input"
                aria-label="Service label"
                value={activeNode.data.label}
                onChange={(e) => update({ label: e.target.value })}
              />
              <p>{selectedService.behavior}</p>
              {["compute", "container", "function"].includes(
                selectedService.family,
              ) && (
                <section className="scaling-policy">
                  <h3>Autoscaling group</h3>
                  <label className="check">
                    <input
                      type="checkbox"
                      checked={!!activeNode.data.autoscale}
                      onChange={(e) =>
                        update({
                          autoscale: e.target.checked,
                          min_replicas: 1,
                          max_replicas: Math.max(10, activeNode.data.replicas),
                          target_utilization: 0.7,
                          scale_delay: 5,
                          cooldown: 10,
                        })
                      }
                    />
                    Enable elastic capacity
                  </label>
                  {activeNode.data.autoscale && (
                    <>
                      <div className="field-pair">
                        <label>
                          Minimum instances
                          <input
                            aria-label="Minimum instances"
                            type="number"
                            min={1}
                            max={100}
                            value={activeNode.data.min_replicas ?? 1}
                            onChange={(e) =>
                              update({
                                min_replicas: Math.max(1, +e.target.value),
                              })
                            }
                          />
                        </label>
                        <label>
                          Maximum instances
                          <input
                            aria-label="Maximum instances"
                            type="number"
                            min={1}
                            max={100}
                            value={activeNode.data.max_replicas ?? 10}
                            onChange={(e) =>
                              update({
                                max_replicas: Math.max(1, +e.target.value),
                              })
                            }
                          />
                        </label>
                      </div>
                      <div className="field-pair">
                        <label>
                          Startup delay · s
                          <input
                            type="number"
                            min={1}
                            max={60}
                            value={activeNode.data.scale_delay ?? 5}
                            onChange={(e) =>
                              update({
                                scale_delay: Math.max(1, +e.target.value),
                              })
                            }
                          />
                        </label>
                        <label>
                          Scale-in cooldown · s
                          <input
                            type="number"
                            min={1}
                            max={120}
                            value={activeNode.data.cooldown ?? 10}
                            onChange={(e) =>
                              update({ cooldown: Math.max(1, +e.target.value) })
                            }
                          />
                        </label>
                      </div>
                      <label>
                        Target utilization
                        <input
                          type="number"
                          min={0.1}
                          max={1}
                          step={0.1}
                          value={activeNode.data.target_utilization ?? 0.7}
                          onChange={(e) =>
                            update({ target_utilization: +e.target.value })
                          }
                        />
                      </label>
                      <p>
                        New replicas increase hourly resource cost after
                        startup. Limits and cooldown can delay recovery.
                      </p>
                    </>
                  )}
                </section>
              )}
              <div className="field-pair">
                <label>
                  Replicas
                  <input
                    type="number"
                    min={1}
                    max={100}
                    value={activeNode.data.replicas}
                    onChange={(e) =>
                      update({ replicas: Math.max(1, +e.target.value) })
                    }
                  />
                </label>
                <label>
                  Capacity / replica
                  <input
                    type="number"
                    min={1}
                    value={activeNode.data.capacity}
                    onChange={(e) =>
                      update({ capacity: Math.max(1, +e.target.value) })
                    }
                  />
                </label>
              </div>
              <div className="field-pair">
                <label>
                  Retries
                  <input
                    type="number"
                    min={0}
                    max={5}
                    value={activeNode.data.retries}
                    onChange={(e) =>
                      update({
                        retries: Math.min(5, Math.max(0, +e.target.value)),
                      })
                    }
                  />
                </label>
                <label>
                  Buffer seconds
                  <input
                    type="number"
                    min={0}
                    max={60}
                    value={activeNode.data.buffer_seconds}
                    onChange={(e) =>
                      update({
                        buffer_seconds: Math.min(
                          60,
                          Math.max(0, +e.target.value),
                        ),
                      })
                    }
                  />
                </label>
              </div>
              <label className="check">
                <input
                  type="checkbox"
                  checked={activeNode.data.breaker}
                  onChange={(e) => update({ breaker: e.target.checked })}
                />
                Circuit breaker with fallback
              </label>
              <div className="field-pair">
                <label>
                  USD / {selectedService.unit}
                  <input
                    type="number"
                    min={0}
                    step="0.001"
                    value={activeNode.data.rate}
                    onChange={(e) =>
                      update({ rate: Math.max(0, +e.target.value) })
                    }
                  />
                </label>
                <label>
                  Storage / transfer GB
                  <input
                    type="number"
                    min={0}
                    value={activeNode.data.storage_gb}
                    onChange={(e) =>
                      update({ storage_gb: Math.max(0, +e.target.value) })
                    }
                  />
                </label>
              </div>
              <a
                className="source-link"
                href={selectedService.pricing_source}
                target="_blank"
                rel="noreferrer"
              >
                {selectedService.provider === "Local" ? "Docker Compose docs ↗" : selectedService.pricing_status === "no-rate-modeled" ? "Service documentation ↗" : "Official pricing ↗"}
              </a>
              <small className="rate-note">
                {activeNode.data.rate === selectedService.rate
                  ? selectedService.pricing_status
                  : "user-specified rate"}{" "}
                · {selectedService.region}
              </small>
            </section>
          )}
          <ScenarioChat schemaFiles={Object.fromEntries(nodes.filter(n=>n.data.projectArtifacts?.files).map(n=>[n.id,Object.fromEntries(Object.entries(n.data.projectArtifacts!.files).filter(([path])=>path.toLowerCase().endsWith(".sql")))]))} scenario={graph()} onApply={(scenario,message)=>{setInjections(scenario.injections);setTarget(scenario.target);setDuration(scenario.duration);setPlan(message);setResult(null);setPlaying(false);}}/>
          {injections.length>0&&<div className="active-scenario" role="status"><strong>Conversational scenario · {injections.length} step{injections.length===1?'':'s'}</strong><p>{plan}</p><button onClick={()=>{setInjections([]);setResult(null);setPlaying(false);}}>Clear scenario</button></div>}
          <section className="fault-controls">
            <div className="section-label">
              <span>QUICK FAULTS / REPLACES THE SCENARIO</span>
              <Zap size={13} />
            </div>
            <div className="fault-options">
              {[
                {
                  id: "outage",
                  label: "Unavailable",
                  sub: "Drop requests",
                  icon: Cloud,
                },
                {
                  id: "latency",
                  label: "Slow response",
                  sub: "Add delay",
                  icon: Radio,
                },
                {
                  id: "throttle",
                  label: "Rate limited",
                  sub: "Reject requests",
                  icon: Shield,
                },
                {
                  id: "overload",
                  label: "Traffic surge",
                  sub: "Exceed capacity",
                  icon: GitBranch,
                },
              ].map((f) => (
                <button
                  className={!injections.length && fault === f.id ? "active" : ""}
                  key={f.id}
                  onClick={() => {
                    setInjections([]);
                    setFault(f.id);
                    setPlan("");
                  }}
                >
                  <f.icon size={16} />
                  <strong>{f.label}</strong>
                  <small>{f.sub}</small>
                </button>
              ))}
            </div>
            <label>
              Target service
              <select
                aria-label="Target service"
                value={target}
                onChange={(e) => {setInjections([]);setTarget(e.target.value);}}
              >
                {modeledNodes.length === 0 && (
                  <option value="">Add a modeled service first</option>
                )}
                {modeledNodes.map((n) => (
                  <option key={n.id} value={n.id}>
                    {n.data.label}
                  </option>
                ))}
              </select>
            </label>
            <div className="field-pair">
              <label>
                Traffic · req/s
                <input
                  aria-label="Request rate"
                  type="number"
                  min={1}
                  value={rps}
                  onChange={(e) => setRps(Math.max(1, +e.target.value))}
                />
              </label>
              <label>
                Fault duration · s
                <input
                  type="number"
                  min={5}
                  max={120}
                  disabled={injections.length>0}
                  value={duration}
                  onChange={(e) =>
                    setDuration(Math.min(120, Math.max(5, +e.target.value)))
                  }
                />
              </label>
            </div>
            <label className="intensity-label">
              Intensity <span>{Math.round(intensity * 100)}%</span>
              <input
                disabled={injections.length>0}
                aria-label="Fault intensity"
                type="range"
                min={0.05}
                max={1}
                step={0.05}
                value={intensity}
                onChange={(e) => setIntensity(+e.target.value)}
              />
            </label>
          </section>

        </div>
        <div className="run-box">
          <div className="cost-preview">
            <span>Estimated monthly baseline</span>
            <button onClick={() => setModal("cost")}>
              {currency(estimate)} <ChevronDown size={12} />
            </button>
          </div>
          <button
            className="run-button"
            aria-label="Run simulation"
            onClick={run}
            disabled={busy || !modeledNodes.length}
          >
            {busy ? (
              <span>Working…</span>
            ) : (
              <>
                <Play size={15} fill="currentColor" />
                Run simulation <span>→</span>
              </>
            )}
          </button>
          <small>Local mathematical model. No cloud credentials.</small>
        </div>
      </aside>
      <input
        ref={file}
        type="file"
        accept="application/json"
        hidden
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) void importBoard(f);
          e.target.value = "";
        }}
      />
      {investigationId && nodes.find(n=>n.id===investigationId) && <Investigation node={nodes.find(n=>n.id===investigationId)} fault={investigationFault} onClose={()=>setInvestigationId(null)}/>}
      {verifyOpen && <VerifyChange onClose={()=>setVerifyOpen(false)}/>}
      {importProjectOpen && <ProjectImport catalog={catalog} onDiscovery={acceptLibrary} onClose={()=>setImportProjectOpen(false)} onLoad={loadClothingProject}/>}
      {projectOpen && <ProjectPreset onClose={()=>setProjectOpen(false)} onLoad={loadClothingProject}/>}
      {codeLab && <CodeLab nodes={nodes} initialId={selected || undefined} onSave={saveCode} onClose={() => setCodeLab(false)} onMap={() => { loadPreset(presets[0]); setCodeLab(false); }} />}
      {modal && (
        <div className="modal-scrim" onClick={() => setModal(null)}>
          <div
            className={`dialog ${modal === "cost" ? "wide" : ""}`}
            role="dialog"
            aria-modal="true"
            aria-label={modal}
            onClick={(e) => e.stopPropagation()}
          >
            <button
              className="close-dialog"
              onClick={() => setModal(null)}
              aria-label="Close dialog"
            >
              <X size={20} />
            </button>
            {modal === "templates" ? (
              <>
                <span className="overline">A HEAD START, NOT A BLANK PAGE</span>
                <h2>Start with a system.</h2>
                <p>
                  Five familiar patterns. Every service and connection is yours
                  to change.
                </p>
                <div className="template-grid">
                  {presets.map((p) => (
                    <button
                      key={p.id}
                      onClick={() => {
                        checkpoint();
                        loadPreset(p);
                      }}
                    >
                      <span className="template-graphic">
                        <Box />
                        <i />
                        <Layers />
                        <i />
                        <Database />
                      </span>
                      <span className="template-provider">
                        {p.provider} · 6 services
                      </span>
                      <strong>{p.name}</strong>
                      <p>{p.desc}</p>
                      <span className="template-link">
                        Use this architecture <ArrowRight size={14} />
                      </span>
                    </button>
                  ))}
                </div>
              </>
            ) : modal === "cost" ? (
              <>
                <span className="overline">TRANSPARENT ASSUMPTIONS</span>
                <h2>The cost sheet.</h2>
                <p>
                  USD, 730 hours/month. These are editable scenario rates, not
                  live quotes. No free tiers, secondary meters, discounts, tax,
                  or cross-cloud egress. An hourly EKS/GKE assumption does not
                  represent the full cluster bill.
                </p>
                <div className="cost-table">
                  <div className="cost-row heading">
                    <span>Service</span>
                    <span>Rate / unit</span>
                    <span>Basis</span>
                  </div>
                  {nodes.map((n) => {
                    const s = catalog.find((s) => s.id === n.data.service)!;
                    return (
                      <div className="cost-row" key={n.id}>
                        <a
                          href={s.pricing_source}
                          target="_blank"
                          rel="noreferrer"
                        >
                          {n.data.label} ↗
                          <small>
                            {s.provider} · {s.region}
                          </small>
                        </a>
                        <span>
                          {n.data.rate.toLocaleString("en-US", {
                            style: "currency",
                            currency: "USD",
                            minimumFractionDigits: 2,
                            maximumFractionDigits: 6,
                          })}
                          <small>{s.unit}</small>
                        </span>
                        <span>
                          {n.data.rate === s.rate
                            ? s.pricing_status
                            : "user-specified rate"}
                        </span>
                      </div>
                    );
                  })}
                </div>
                <div className="cost-total">
                  Modeled monthly baseline<strong>{currency(estimate)}</strong>
                </div>
              </>
            ) : (
              <>
                <span className="overline">THE WORKBENCH</span>
                <h2>Sketch. Break. Understand.</h2>
                <div className="help-list">
                  <p>
                    <b>1. Build</b> Drag or click services to add them. Drag the
                    right connection handle to another service’s left handle.
                    Arrows mean caller → dependency.
                  </p>
                  <p>
                    <b>2. Navigate</b> Scroll to zoom, middle/right drag to pan,
                    left drag to select. Use the minimap and fit-view control.
                    Delete removes selected elements; undo restores graph edits.
                  </p>
                  <p>
                    <b>3. Experiment</b> Pick a target and fault, or ask the
                    planner. Review the target and press Run simulation. Scrub
                    the timeline, pause, or change playback speed.
                  </p>
                  <p>
                    <b>4. Improve</b> Select a node to change replicas,
                    capacity, retries, or fallback. Rerun and compare the
                    exported evidence.
                  </p>
                  <p>
                    <b>Boundaries</b> This is a deterministic educational model,
                    not an AWS/Azure/GCP emulator. The original Docker lab
                    remains available at{" "}
                    <a href="/docker">the Docker dashboard</a> and through{" "}
                    <code>make demo</code>.
                  </p>
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
export default function App() {
  return (
    <ReactFlowProvider>
      <Workbench />
    </ReactFlowProvider>
  );
}
