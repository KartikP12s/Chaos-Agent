import AccessGate from "./components/AccessGate";
import React, { Suspense, lazy } from "react";
import ReactDOM from "react-dom/client";
const isDocker = location.pathname === "/docker";
const App = lazy(async () => {
  if (location.pathname === "/studio") {
    await import("./studio/studio.css");
    return import("./studio/Studio");
  }
  if (isDocker) {
    await import("./legacy/dashboard.css");
    return import("./legacy/DockerDashboard");
  }
  await import("./style.css");
  return import("./App");
});
ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <Suspense
      fallback={
        <p style={{ padding: 30, fontFamily: "sans-serif" }}>
          Opening workspace…
        </p>
      }
    >
      <AccessGate><App /></AccessGate>
    </Suspense>
  </React.StrictMode>,
);
