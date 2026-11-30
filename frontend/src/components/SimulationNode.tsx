import CodeReplay from "./CodeReplay";
import ReplicaGroup from "./ReplicaGroup";
import StoryBubble from "./StoryBubble";
import { useState } from "react";
import { Handle, Position } from "@xyflow/react";
import {
  Box,
  Database,
  Layers,
  Waypoints,
  GitBranch,
  Shield,
  Zap,
  UserRound,
  Clock3,
  Unplug,
  TriangleAlert,
  CheckCircle2,
  ArrowUpRight,
  Link2,
  ChevronDown,
} from "lucide-react";
const icons: Record<string, typeof Box> = {
  database: Database,
  nosql: Database,
  storage: Database,
  cache: Layers,
  queue: Layers,
  stream: Layers,
  gateway: Waypoints,
  loadbalancer: GitBranch,
  security: Shield,
  identity: Shield,
  function: Zap,
};
const colors: Record<string, string> = {
  AWS: "#b66b20",
  Azure: "#2674bd",
  GCP: "#458369",
};
const money = (v: number) =>
  v.toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 5,
  });
export default function SimulationNode({
  data,
  selected,
}: {
  data: any;
  selected?: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  if (data.projectArtifacts?.inventoryOnly) {
    const evidence = data.projectArtifacts;
    return (
      <article
        className={`cloud-node inventory-only-node ${selected ? "chosen" : ""}`}
      >
        <Handle type="target" position={Position.Left} />
        <span className="inventory-node-provider">
          {evidence.provider || "Declared resource"}
        </span>
        <h3>{data.label}</h3>
        <p>{evidence.role}</p>
        <small>{evidence.evidence}</small>
        <small>Architecture only</small>
        {evidence.patterns?.map((pattern: string) => (
          <small key={pattern}>{pattern}</small>
        ))}
        {evidence.documentation && (
          <a
            className="nodrag nopan"
            href={evidence.documentation}
            target="_blank"
            rel="noreferrer"
          >
            Official documentation ↗
          </a>
        )}
        <button className="nodrag nopan" onClick={(event) => {
          event.stopPropagation();
          data.startConnect();
        }}>
          Connect
        </button>
        <Handle type="source" position={Position.Right} />
      </article>
    );
  }
  const s = data.catalog;
  const hasModeledPrice =
    s?.pricing_status !== "no-rate-modeled" || data.rate > 0;
  const group =
    !!data.autoscale &&
    ["compute", "container", "function"].includes(s?.family);
  const Telemetry = group ? "details" : "div";
  const fixed = !["instance-hour", "million requests"].includes(s?.unit);
  const Icon = icons[s?.family] || Box;
  const bad = data.state && data.state !== "healthy";
  const running = data.latency !== undefined;
  const hourly = data.hourly ?? (data.monthly ?? data.baselineMonthly) / 730;
  const delta = hourly - data.baselineMonthly / 730;
  const busy =
    data.rps > (data.capacity_total ?? data.capacity * data.replicas);
  const mode = busy ? "overload" : bad ? data.fault : "healthy";
  const Token =
    mode === "latency"
      ? Clock3
      : mode === "throttle"
        ? Shield
        : mode === "outage"
          ? Unplug
          : UserRound;
  const count = busy ? 12 : mode === "latency" ? 4 : 6;
  return (
    <div
      className={`cloud-node simulation-node ${group ? "autoscaling-boundary" : ""} ${selected ? "chosen" : ""} ${data.state || ""} ${data.connecting ? "connection-source" : ""}`}
    >
      {data.investigate && (
        <button
          className="code-node-badge nodrag nopan"
          onClick={(e) => {
            e.stopPropagation();
            data.investigate();
          }}
        >
          Investigate application · routes, SQL &amp; traces
        </button>
      )}
      {data.projectArtifacts?.evidence && (
        <details className="code-node-badge nodrag nopan">
          <summary>Source evidence</summary>
          <small>{data.projectArtifacts.evidence}</small>
          {data.projectArtifacts.patterns?.map((pattern: string) => (
            <small key={pattern}>{pattern}</small>
          ))}
          {data.projectArtifacts.documentation && (
            <a
              className="nodrag nopan"
              href={data.projectArtifacts.documentation}
              target="_blank"
              rel="noreferrer"
            >
              Official documentation ↗
            </a>
          )}
        </details>
      )}
      {data.projectArtifacts && data.openProject && (
        <button
          className="code-node-badge nodrag nopan"
          onClick={(e) => {
            e.stopPropagation();
            data.openProject();
          }}
        >
          {data.projectArtifacts.role} ·{" "}
          {Object.keys(data.projectArtifacts.files).length} files
        </button>
      )}
      {data.codeReplay && <CodeReplay replay={data.codeReplay} />}
      {data.code && (
        <button
          className="code-node-badge nodrag nopan"
          onClick={(e) => {
            e.stopPropagation();
            data.openCode();
          }}
        >
          Code: {data.code.name} ·{" "}
          {data.code.recording ? "Recorded" : "Not run"}
        </button>
      )}
      {data.story && <StoryBubble data={data} />}
      {(data.cache_hit_rate !== undefined ||
        data.stale_fraction !== undefined ||
        data.queue_backlog !== undefined ||
        data.redelivery_fraction !== undefined ||
        data.telemetry_loss_fraction !== undefined) && (
        <div className="mechanism-meters">
          {data.cache_hit_rate !== undefined && (
            <span>
              Cache hits <b>{(data.cache_hit_rate * 100).toFixed(0)}%</b>
              <i style={{ width: `${data.cache_hit_rate * 100}%` }} />
              Origin demand <b>{data.origin_rps?.toLocaleString()} req/s</b>
            </span>
          )}
          {data.stale_fraction !== undefined && (
            <span>
              Stale responses <b>{(data.stale_fraction * 100).toFixed(0)}%</b>
            </span>
          )}
          {data.queue_backlog !== undefined && (
            <span>
              Backlog <b>{data.queue_backlog.toLocaleString()} messages</b>
              <small>Delivering {data.delivery_rps?.toLocaleString()}/s</small>
            </span>
          )}
          {data.redelivery_fraction !== undefined && (
            <span>
              Extra deliveries{" "}
              <b>{(data.redelivery_fraction * 100).toFixed(0)}%</b>
            </span>
          )}
          {data.telemetry_loss_fraction !== undefined && (
            <span>
              Telemetry missing{" "}
              <b>{(data.telemetry_loss_fraction * 100).toFixed(0)}%</b>
            </span>
          )}
        </div>
      )}
      <Handle
        type="target"
        position={Position.Left}
        aria-label={`Connect into ${data.label}`}
        className="easy-handle"
      />
      <span className="port-label in-label">IN</span>
      <div className="node-provider">
        <span style={{ color: colors[s?.provider] }}>{s?.provider}</span>
        <span className="node-status">
          {data.executionOutcome || data.state || "ready"}
        </span>
      </div>
      <div className="node-main">
        <span className="service-icon" style={{ color: colors[s?.provider] }}>
          <Icon size={23} />
        </span>
        <div>
          <strong title={data.label}>{data.label}</strong>
          <small>{s?.name}</small>
        </div>
      </div>
      {group && <ReplicaGroup data={data} />}
      <Telemetry
        className={group ? "group-telemetry nodrag nopan" : "service-telemetry"}
      >
        {group && <summary>Group metrics &amp; failure details</summary>}
        {running ? (
          <>
            <div className="live-explanation">
              <span>
                {data.phase || "observation"} · +{data.tick}s
              </span>
              <p>{data.explanation || data.reason}</p>
            </div>
            <div
              className={`traffic-stage ${mode} ${data.playing ? "moving" : "paused"}`}
              aria-label={`${data.label}: ${Math.round(data.rps)} requests per second`}
            >
              <span className="traffic-origin">
                {data.entry ? "USERS" : "REQUESTS"}
              </span>
              <div className="traffic-lane">
                {Array.from({ length: count }, (_, i) => (
                  <span
                    className="request-person"
                    key={i}
                    style={{
                      animationDelay: `-${i * (busy ? 0.17 : 0.43)}s`,
                      animationDuration: `${(mode === "latency" ? 5 : busy ? 1.2 : 2.8) / (data.speed || 1)}s`,
                      animationPlayState: data.playing ? "running" : "paused",
                    }}
                  >
                    <Token size={13} />
                  </span>
                ))}
              </div>
              <span className={`traffic-gate ${bad ? "blocked" : ""}`}>
                {bad ? <TriangleAlert size={16} /> : <CheckCircle2 size={16} />}
              </span>
            </div>
            <div className="node-live-metrics">
              <span>
                <b>{Math.round(data.rps).toLocaleString()}</b> req/s
              </span>
              <span>
                <b>{Math.round(data.latency).toLocaleString()}</b> ms
              </span>
              <span className={bad ? "error-number" : ""}>
                <b>{(data.error * 100).toFixed(0)}%</b> errors
              </span>
            </div>
            {data.behavior_trace?.length > 0 && (
              <div
                className="behavior-observed"
                aria-label="Modeled call results"
              >
                {data.behavior_trace
                  .slice(0, 3)
                  .map((trace: any, i: number) => (
                    <div key={i}>
                      <code>
                        {trace.operation} {trace.resource}
                      </code>
                      <strong>{trace.code || trace.outcome}</strong>
                      <small>
                        {trace.affected_calls} / {trace.matched_calls} calls
                        this second
                        {trace.delay_ms ? ` · ${trace.delay_ms} ms` : ""}
                      </small>
                    </div>
                  ))}
              </div>
            )}
            <div className="capacity-track">
              <i
                style={{
                  width: `${Math.min(100, (data.rps / (data.capacity_total ?? data.capacity * data.replicas)) * 100)}%`,
                  background: busy ? "#c7654f" : "#89a475",
                }}
              />
            </div>
            <div className="capacity-caption">
              {busy ? "Capacity exceeded" : "Capacity"} ·{" "}
              {Math.round(
                data.capacity_total ?? data.capacity * data.replicas,
              ).toLocaleString()}{" "}
              req/s
            </div>
            <button
              className={`node-incident nodrag nopan ${bad ? "incident-active" : ""}`}
              onClick={(e) => {
                e.stopPropagation();
                setExpanded(!expanded);
              }}
              aria-expanded={expanded}
            >
              <span>
                {bad ? <TriangleAlert size={13} /> : <CheckCircle2 size={13} />}
                <b>
                  {data.mechanism_labels?.length
                    ? data.mechanism_labels.join(" + ")
                    : busy
                      ? "Traffic overload"
                      : bad
                        ? mode === "latency"
                          ? "Slow response"
                          : mode === "throttle"
                            ? "Requests rejected"
                            : data.error >= 0.5
                              ? "Service failing"
                              : "Partial failure"
                        : "Requests handled"}
                </b>
              </span>
              <ChevronDown size={13} />
            </button>
            {expanded && (
              <div className="incident-detail nodrag nopan">
                <strong>At t + {data.tick}s</strong>
                <p>{data.mechanism_story || data.reason}</p>
                <p>
                  {Math.round(data.rps * data.error).toLocaleString()} modeled
                  failed requests/s.{" "}
                  {data.breaker
                    ? "Fallback configured."
                    : "No fallback configured."}
                </p>
                <small>Model output, not live cloud telemetry.</small>
              </div>
            )}
          </>
        ) : (
          <div className="node-meta">
            <span>
              {data.replicas} replica{data.replicas > 1 ? "s" : ""}
            </span>
            <span>{s?.region}</span>
          </div>
        )}
      </Telemetry>
      {hasModeledPrice ? (
        <div className="node-cost" aria-label={`Cost for ${data.label}`}>
          <div>
            <small>
              {fixed
                ? "FIXED MONTHLY ALLOCATION"
                : group
                  ? "RUNNING INSTANCES / HOUR"
                  : "CURRENT COST / HOUR"}
            </small>
            <strong>
              {money(fixed ? (data.monthly ?? data.baselineMonthly) : hourly)}
              <em>{fixed ? "/mo" : "/hr"}</em>
            </strong>
          </div>
          <span
            className={
              delta > 0.000001
                ? "cost-up"
                : delta < -0.000001
                  ? "cost-down"
                  : "cost-flat"
            }
          >
            {Math.abs(delta) > 0.000001 ? (
              <>
                {delta > 0 ? "+" : "−"}
                {money(Math.abs(delta))}
              </>
            ) : (
              "No change"
            )}
            <small>/hr vs baseline</small>
          </span>
        </div>
      ) : (
        <div className="node-cost">
          <small>No rate modeled</small>
        </div>
      )}
      {running && hasModeledPrice && (
        <div className="accrued-cost">
          <span>Accrued in simulation</span>
          <b>${Number(data.accrued || 0).toFixed(6)}</b>
          <span>
            {data.replicas} active
            {data.pending_replicas !== data.replicas
              ? ` → ${data.pending_replicas} requested`
              : ""}
          </span>
        </div>
      )}
      <div className="node-connect-row">
        <span>
          {data.breaker ? (
            <>
              <Shield size={11} /> Fallback
            </>
          ) : running ? (
            "Illustrative request flow"
          ) : (
            s?.unit
          )}
        </span>
        <button
          className="nodrag nopan connect-service"
          onClick={(e) => {
            e.stopPropagation();
            data.startConnect();
          }}
          aria-label={`Connect from ${data.label}`}
        >
          <Link2 size={12} />
          {data.connecting ? "Cancel" : "Connect"}
          <ArrowUpRight size={12} />
        </button>
      </div>
      <Handle
        type="source"
        position={Position.Right}
        aria-label={`Connect out of ${data.label}`}
        className="easy-handle"
      />
      <span className="port-label out-label">OUT</span>
    </div>
  );
}
