import { useEffect, useState } from "react";
export default function ProjectImport({
  catalog,
  onClose,
  onLoad,
  onDiscovery,
}: {
  catalog: any[];
  onClose: () => void;
  onLoad: (project: any) => void;
  onDiscovery: (library: any) => void;
}) {
  const [environments, setEnvironments] = useState<any[]>([]),
    [environment, setEnvironment] = useState(""),
    [comparison, setComparison] = useState<any>(null);
  useEffect(() => {
    fetch("/api/connected/environments")
      .then((r) => (r.ok ? r.json() : []))
      .then(setEnvironments)
      .catch(() => {});
  }, []);
  const [repositories, setRepositories] = useState<string[]>([]);
  useEffect(() => {
    fetch("/api/projects/github/repositories")
      .then((r) => (r.ok ? r.json() : null))
      .then((v) => setRepositories(v?.repositories || []))
      .catch(() => {});
  }, []);
  const [url, setUrl] = useState(""),
    [ref, setRef] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [project, setProject] = useState<any>(null),
    [profileId, setProfileId] = useState("");
  const profile = project?.profiles?.find((p: any) => p.id === profileId);
  const manifest = profile || project?.manifest;
  async function scan(path: string, body: BodyInit, headers?: HeadersInit) {
    setBusy(true);
    setError("");
    setProject(null);
    setComparison(null);
    try {
      const r = await fetch("/api/projects/" + path, {
        method: "POST",
        headers,
        body,
      });
      const data = await r.json();
      if (!r.ok)
        throw Error(
          typeof data.detail === "string"
            ? data.detail
            : "Import rejected; check the repository and branch.",
        );
      if (data.library) onDiscovery(data.library);
      setProject(data);
      setProfileId(
        data.profiles?.find((p: any) => p.id !== "local")?.id ||
          data.profiles?.[0]?.id ||
          "",
      );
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
        aria-label="Import project architecture"
      >
        <button className="code-close" onClick={onClose}>
          Close
        </button>
        <h2>Repository → architecture</h2>
        <p>
          Bring your application onto the whiteboard. Review detected services
          and their simulation equivalents, then use the existing fault agent
          and canvas.
        </p>
        {repositories.length > 0 && (
          <label>
            Configured GitHub repositories
            <select
              value={
                repositories.find((r) => "https://github.com/" + r === url) ||
                ""
              }
              onChange={(e) =>
                setUrl(
                  e.target.value ? "https://github.com/" + e.target.value : "",
                )
              }
            >
              <option value="">Choose a repository</option>
              {repositories.map((r) => (
                <option key={r}>{r}</option>
              ))}
            </select>
          </label>
        )}
        <label>
          GitHub repository
          <input
            aria-label="GitHub repository"
            placeholder="https://github.com/owner/repository"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
          />
        </label>
        <label>
          Branch, tag or commit (optional)
          <input
            aria-label="Repository ref"
            placeholder="Repository default branch"
            value={ref}
            onChange={(e) => setRef(e.target.value)}
          />
        </label>
        <div className="code-actions">
          <button
            disabled={busy || !url.trim()}
            onClick={() =>
              scan("github", JSON.stringify({ url: url.trim(), ref: ref.trim() }), {
                "Content-Type": "application/json",
              })
            }
          >
            Scan GitHub repository
          </button>
          <label>
            Or upload a project ZIP
            <input
              aria-label="Project ZIP"
              type="file"
              accept=".zip"
              disabled={busy}
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) {
                  if (f.size > 12000000)
                    setError("ZIP must be smaller than 12 MB");
                  else
                    void scan("archive", f, {
                      "Content-Type": "application/zip",
                    });
                }
              }}
            />
          </label>
        </div>
        <p>
          Private repositories require a configured read-only GitHub
          installation or a ZIP export. Environment files, dependency folders
          and key files are excluded. Remove secrets embedded in source before
          importing.
        </p>
        {busy && (
          <p role="status">Reading files and discovering service boundaries…</p>
        )}
        {error && <p role="alert">{error}</p>}
        {project && (
          <>
            {project.profiles?.length > 0 && (
              <label>
                Architecture profile
                <select
                  value={profileId}
                  onChange={(event) => {
                    setProfileId(event.target.value);
                    setComparison(null);
                  }}
                >
                  {project.profiles.map((p: any) => (
                    <option key={p.id} value={p.id}>
                      {p.label} · {p.source}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <h3>Review architecture · {manifest.services.length} services</h3>
            <p>
              {project.scanned_files} files scanned · {manifest.edges.length}{" "}
              inferred connections
            </p>
            <p>{profile?.notice || project.notice}</p>
            {project.library?.added?.length > 0 && (
              <p role="status">
                Added to your library:{" "}
                {project.library.services
                  .filter((s: any) => project.library.added.includes(s.id))
                  .map((s: any) => s.name)
                  .join(", ")}
                .
              </p>
            )}

            {environments.length > 0 && (
              <details>
                <summary>Compare with a connected environment</summary>
                <select
                  aria-label="Compare against environment"
                  value={environment}
                  onChange={(e) => {
                    setEnvironment(e.target.value);
                    setComparison(null);
                  }}
                >
                  <option value="">Choose an environment</option>
                  {environments.map((e) => (
                    <option key={e.id} value={e.id}>
                      {e.inventory.name}
                    </option>
                  ))}
                </select>
                <button
                  disabled={!environment || busy}
                  onClick={async () => {
                    setBusy(true);
                    try {
                      const r = await fetch(
                        "/api/connected/environments/" +
                          environment +
                          "/reconcile",
                        {
                          method: "POST",
                          headers: { "Content-Type": "application/json" },
                          body: JSON.stringify({
                            labels: manifest.services.map((s: any) => s.label),
                            relationships:
                              manifest.relationships?.map((r: any) => [
                                r.source,
                                r.target,
                              ]) || manifest.edges,
                          }),
                        },
                      );
                      if (!r.ok) throw Error("Environment comparison failed");
                      setComparison(await r.json());
                    } catch (e) {
                      setError((e as Error).message);
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  Compare deployment evidence
                </button>
                {comparison && (
                  <>
                    <p>
                      {comparison.connector_online
                        ? "Connector online"
                        : "Connector offline"}{" "}
                      · {comparison.workloads.length} registered workloads
                    </p>
                    {comparison.resources.map((r: any, i: number) => (
                      <p key={i}>
                        {r.label} · {r.state}
                        {r.recent_spans ? " · recent traces" : ""} ·{" "}
                        {r.adapters.join(", ") || "No registered fault adapter"}
                      </p>
                    ))}
                    {comparison.relationships.map((r: any, i: number) => (
                      <p key={i}>
                        {r.source} → {r.target} · {r.state}
                      </p>
                    ))}
                    <small>{comparison.limits}</small>
                  </>
                )}
              </details>
            )}
            {project.insights && (
              <details>
                <summary>
                  Source evidence · {project.insights.facts.length} routes ·{" "}
                  {project.insights.hypotheses.length} hypotheses
                </summary>
                {project.insights.facts.map((f: any, i: number) => (
                  <p key={i}>
                    {f.method} {f.path} — {f.file}:{f.line} ({f.confidence})
                  </p>
                ))}
                {(project.insights.dependencies || []).map(
                  (d: any, i: number) => (
                    <p key={i}>
                      {d.kind} import `{d.library}` · {d.file}:{d.line}
                    </p>
                  ),
                )}
                {project.insights.hypotheses.map((h: any, i: number) => (
                  <p key={i}>
                    <b>{h.title}</b> · {h.file}:{h.line}
                    <br />
                    {h.evidence}
                    <br />
                    Test: {h.test}
                    <br />
                    {h.limitation}
                  </p>
                ))}
              </details>
            )}
            {manifest.services.map((s: any, i: number) => (
              <article key={i}>
                <h3>{s.label}</h3>
                <small>Evidence: {s.evidence}</small>
                <label>
                  {s.review_only ? "Declared resource" : "Simulation service"}
                  <select
                    aria-label={`Service type for ${s.label}`}
                    value={s.service || ""}
                    disabled={s.review_only}
                    onChange={(e) =>
                      setProject((current: any) => {
                        const services = manifest.services.map(
                          (v: any, j: number) =>
                            j === i ? { ...v, service: e.target.value } : v,
                        );
                        if (!profile)
                          return {
                            ...current,
                            manifest: { ...current.manifest, services },
                          };
                        return {
                          ...current,
                          profiles: current.profiles.map((p: any) =>
                            p.id === profileId ? { ...p, services } : p,
                          ),
                        };
                      })
                    }
                  >
                    {!s.service && (
                      <option value="">No simulation model</option>
                    )}
                    {catalog
                      .filter((c) => c.id !== "Local:declared-resource")
                      .map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.provider} · {c.name}
                        </option>
                      ))}
                  </select>
                </label>
                <p>
                  {s.role} · {s.files.length} source/schema files
                  {s.review_only ? " · Architecture only" : ""}
                  {s.patterns?.length ? " · " + s.patterns.join(", ") : ""}
                </p>
              </article>
            ))}
            {profile?.relationships?.length > 0 && (
              <details>
                <summary>Connection evidence</summary>
                <ul>
                  {profile.relationships.map((r: any, i: number) => (
                    <li key={i}>
                      {manifest.services[r.source].label} →{" "}
                      {manifest.services[r.target].label}
                      {!r.modeled && " (architecture only)"} · {r.evidence}
                    </li>
                  ))}
                </ul>
              </details>
            )}
            {(profile?.findings || project.findings).map(
              (f: string, i: number) => (
                <p key={i}>{f}</p>
              ),
            )}
            <p>
              Loading replaces the current canvas; Undo restores it. Inferred
              topology remains editable. Importing does not run or deploy the
              application.
            </p>
            <button
              disabled={
                !(
                  profile?.retain_inventory ||
                  manifest.services.some((s: any) => !s.review_only)
                ) ||
                (profile?.retain_inventory &&
                  !catalog.some((c) => c.id === "Local:declared-resource")) ||
                manifest.services.some(
                  (s: any) =>
                    !s.review_only && !catalog.some((c) => c.id === s.service),
                )
              }
              onClick={() => {
                if (profile?.retain_inventory) {
                  onLoad({ ...project, manifest });
                  return;
                }
                const remap = new Map<number, number>();
                const services = manifest.services.filter(
                  (s: any, i: number) => {
                    if (s.review_only) return false;
                    remap.set(i, remap.size);
                    return true;
                  },
                );
                const edges = manifest.edges
                  .filter(([a, b]: number[]) => remap.has(a) && remap.has(b))
                  .map(([a, b]: number[]) => [remap.get(a), remap.get(b)]);
                onLoad({
                  ...project,
                  manifest: { name: manifest.name, services, edges },
                });
              }}
            >
              Load reviewed architecture
            </button>
          </>
        )}
      </section>
    </div>
  );
}
