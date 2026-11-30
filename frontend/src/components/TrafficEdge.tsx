import { BaseEdge, getSmoothStepPath } from "@xyflow/react";
import type { EdgeProps } from "@xyflow/react";
export default function TrafficEdge(props: EdgeProps) {
  const [path] = getSmoothStepPath({ ...props, borderRadius: 16 });
  const d = props.data as
    | {
        running?: boolean;
        playing?: boolean;
        paused?: boolean;
        fault?: string;
        bad?: boolean;
        surge?: boolean;
        speed?: number;
      }
    | undefined;
  const count = d?.paused ? 0 : d?.surge ? 10 : 3;
  const seconds =
    (d?.bad && d.fault === "latency" ? 6 : d?.surge ? 1.8 : 3) /
    (d?.speed || 1);
  return (
    <>
      <BaseEdge
        id={props.id}
        path={path}
        style={props.style}
        interactionWidth={28}
      />
      {d?.running &&
        Array.from({ length: count }, (_, i) => (
          <g
            key={i}
            className={`flow-person ${d.bad ? "impacted" : ""}`}
            style={{
              offsetPath: `path('${path}')`,
              offsetRotate: "0deg",
              animationDuration: `${seconds}s`,
              animationDelay: `-${(i * seconds) / count}s`,
              animationPlayState: d.playing ? "running" : "paused",
            }}
          >
            <circle
              r="9"
              fill={d.bad ? "#fff0e9" : "#f5faf2"}
              stroke={d.bad ? "#d18c72" : "#a4b79a"}
              strokeWidth="1"
            />
            {d.bad && d.fault === "outage" ? (
              <path
                d="m-3-3 6 6m0-6-6 6"
                fill="none"
                stroke="#b95036"
                strokeWidth="1.6"
              />
            ) : d.bad && d.fault === "latency" ? (
              <>
                <circle r="5" fill="none" stroke="#b48438" />
                <path d="M0-3V0L3 2" fill="none" stroke="#b48438" />
              </>
            ) : d.bad && d.fault === "throttle" ? (
              <path d="M-4 0H4" stroke="#b95036" strokeWidth="2" />
            ) : (
              <>
                <circle
                  cy="-2.5"
                  r="2.3"
                  fill={d.bad ? "#bd6b50" : "#66855a"}
                />
                <path
                  d="M-4 5V3Q0-1 4 3V5"
                  fill={d.bad ? "#bd6b50" : "#66855a"}
                />
              </>
            )}
          </g>
        ))}
    </>
  );
}
