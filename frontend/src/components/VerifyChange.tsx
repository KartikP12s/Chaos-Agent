import { useEffect, useState } from "react";
async function api(path: string, body?: unknown) {
  const r = await fetch(
    "/api/experiments" + path,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
  );
  const v = await r.json();
  if (!r.ok)
    throw Error(
      typeof v.detail === "string" ? v.detail : JSON.stringify(v.detail),
    );
  return v;
}
export default function VerifyChange({ onClose }: { onClose: () => void }) {
  const [projects, setProjects] = useState<any[]>([]),
    [id, setId] = useState(""),
    [changes, setChanges] = useState("{}"),
    [reason, setReason] = useState(""),
    [failedRun, setFailedRun] = useState(""),
    [sweep, setSweep] = useState<any>(null),
    [delays, setDelays] = useState("100, 250, 500, 1000"),
    [candidate, setCandidate] = useState<any>(null),
    [job, setJob] = useState<any>(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const [spec, setSpec] = useState(
    JSON.stringify(
      {
        request: { method: "GET", path: "/products" },
        fault: { kind: "status", target: "inventory", status: 503 },
        expected_status: 200,
        max_latency_ms: 500,
        requests_per_phase: 1,
      },
      null,
      2,
    ),
  );
  useEffect(() => {
    api("/projects")
      .then(setProjects)
      .catch((e) => setError(e.message));
  }, []);
  useEffect(() => {
    if (job?.status !== "running") return;
    let live = true;
    const timer = setInterval(
      () =>
        api("/verifications/" + job.id)
          .then((v) => {
            if (live) setJob(v);
          })
          .catch((e) => setError(e.message)),
      1500,
    );
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [job?.id, job?.status]);
  useEffect(() => {
    if (sweep?.status !== "running") return;
    const timer = setInterval(
      () =>
        api("/sweeps/" + sweep.id)
          .then(setSweep)
          .catch((e) => setError(e.message)),
      1500,
    );
    return () => clearInterval(timer);
  }, [sweep?.id, sweep?.status]);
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
  return (
    <div className="modal-scrim">
      <section
        className="dialog code-lab"
        role="dialog"
        aria-label="Verify a code change"
      >
        <button className="code-close" onClick={onClose}>
          Close
        </button>
        <h2>Propose. Review. Repeat.</h2>
        <p>
          Create an isolated candidate from a trusted project imported in the
          executable studio. Two matched trials run against the original and
          candidate in local Docker. Nothing is merged or deployed.
        </p>
        {error && <p role="alert">{error}</p>}
        <label>
          Original project
          <select
            value={id}
            onChange={(e) => {
              setId(e.target.value);
              setCandidate(null);
            }}
          >
            <option value="">Choose a project</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} · {p.revision?.slice(0, 8)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Experiment contract · JSON
          <textarea value={spec} onChange={(e) => setSpec(e.target.value)} />
        </label>
        <label>
          Dependency delays in milliseconds, separated by commas
          <input value={delays} onChange={(e) => setDelays(e.target.value)} />
        </label>
        <button
          disabled={busy || !id || sweep?.status === "running"}
          onClick={() =>
            act(async () =>
              setSweep(
                await api("/sweeps", {
                  experiment: {
                    ...JSON.parse(spec),
                    project_id: id,
                    mode: "fixture",
                    target_ids: [],
                  },
                  delays_ms: delays.split(",").map((value) => Number(value.trim())),
                }),
              ),
            )
          }
        >
          Explore bounded dependency delays
        </button>
        {sweep && (
          <p>
            Exploration: {sweep.status} · first observed failing delay:{" "}
            {sweep.first_observed_failure_ms ?? "not established"} ms
            <br />
            {sweep.reason || sweep.limits}
          </p>
        )}
        <label>
          Completed failing run ID for AI proposal
          <input
            value={failedRun}
            onChange={(e) => setFailedRun(e.target.value)}
          />
        </label>
        <button
          disabled={busy || !id || !failedRun}
          onClick={() =>
            act(async () => {
              setCandidate(
                await api("/candidates/suggest", {
                  project_id: id,
                  run_id: failedRun,
                }),
              );
              setJob(null);
            })
          }
        >
          Ask AI for a reviewable fix
        </button>
        <p>
          This sends the selected source and check summaries to your configured
          LLM. A generated patch is a proposal until the repeat experiment
          verifies it.
        </p>
        <label>
          Proposed replacements · JSON file paths to complete file contents
          <textarea
            value={changes}
            onChange={(e) => {
              setChanges(e.target.value);
              setCandidate(null);
            }}
          />
        </label>
        <label>
          Why this change should help
          <input value={reason} onChange={(e) => setReason(e.target.value)} />
        </label>
        <button
          disabled={busy || !id || !reason}
          onClick={() =>
            act(async () => {
              const source = await api("/projects/" + id);
              setCandidate(
                await api("/candidates", {
                  project_id: id,
                  expected_revision: source.revision,
                  replacements: JSON.parse(changes),
                  rationale: reason,
                }),
              );
              setJob(null);
            })
          }
        >
          Create reviewable candidate
        </button>
        {candidate && (
          <>
            <h3>Review source diff</h3>
            <pre>{candidate.diff}</pre>
            <button
              onClick={() => {
                const u = URL.createObjectURL(
                  new Blob([candidate.diff], { type: "text/x-diff" }),
                );
                const a = document.createElement("a");
                a.href = u;
                a.download = "faultline-candidate.diff";
                a.click();
                setTimeout(() => URL.revokeObjectURL(u), 1000);
              }}
            >
              Download candidate diff
            </button>
            <button
              disabled={busy || job?.status === "running"}
              onClick={() =>
                act(async () =>
                  setJob(
                    await api("/verifications", {
                      candidate_id: candidate.id,
                      reviewed_revision: candidate.candidate_revision,
                      repetitions: 2,
                      experiment: {
                        ...JSON.parse(spec),
                        project_id: candidate.baseline,
                        mode: "fixture",
                        target_ids: [],
                      },
                    }),
                  ),
                )
              }
            >
              Run two matched local trials
            </button>
          </>
        )}
        {job && (
          <>
            <h3>
              {job.status} ·{" "}
              {job.verified
                ? "Improvement verified for these trials"
                : "Improvement not established"}
            </h3>
            {job.pairs?.map((p: any, i: number) => (
              <p key={i}>
                Trial {i + 1} · {p.before} → {p.after}
                <br />
                Passing checks delta: {p.comparison.delta_passed}
              </p>
            ))}
            <p>{job.error || job.limitation}</p>
            <pre>{JSON.stringify(job, null, 2)}</pre>
          </>
        )}
      </section>
    </div>
  );
}
