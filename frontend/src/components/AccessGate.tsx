import { useEffect, useState, type ReactNode } from "react";
export default function AccessGate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<any>(null),
    [token, setToken] = useState(""),
    [error, setError] = useState("");
  async function refresh() {
    try {
      const r = await fetch("/api/access/session");
      if (!r.ok) throw Error("Cannot read workspace access configuration");
      setState(await r.json());
    } catch (e) {
      setError((e as Error).message);
    }
  }
  useEffect(() => {
    void refresh();
  }, []);
  if (state && (!state.enabled || state.user))
    return (
      <>
        {state.enabled && (
          <div
            style={{
              padding: 8,
              background: "#edf2fb",
              fontFamily: "sans-serif",
            }}
          >
            Signed in as {state.user.name} · {state.user.role}{" "}
            <button
              onClick={async () => {
                await fetch("/api/access/session", { method: "DELETE" });
                await refresh();
              }}
            >
              Sign out
            </button>
          </div>
        )}
        {children}
      </>
    );
  return (
    <main
      style={{
        maxWidth: 420,
        margin: "15vh auto",
        padding: 30,
        fontFamily: "sans-serif",
      }}
    >
      <h1>Faultline workspace</h1>
      {state && <p>Use the workspace credential issued by your administrator.</p>}
      {error && <p role="alert">{error}</p>}
      {error && !state && (
        <p>Start the local API with <code>make api</code>, then reload this page.</p>
      )}
      {state && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            const r = await fetch("/api/access/session", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ token }),
            });
            if (!r.ok) {
              setError("Sign-in failed");
              return;
            }
            setToken("");
            setError("");
            await refresh();
          }}
        >
          <label>
            Workspace credential
            <input
              type="password"
              autoComplete="off"
              value={token}
              onChange={(e) => setToken(e.target.value)}
            />
          </label>
          <button>Sign in</button>
        </form>
      )}
    </main>
  );
}
