# 45-second demonstration

Prepare `make lab`, `make api`, and `make web`. Warm the containers once. Use the browser's desktop viewport and a new investigation. Record actual execution; edit waiting time for pacing rather than fabricating state transitions.

| Time | Screen | Voiceover |
|---|---|---|
| 0–5s | Open `/products`, then dashboard topology | “This API works. Until its database stops responding.” |
| 5–10s | New investigation → review hypothesis → approval | “The agent proposes one controlled failure inside a local Docker lab.” |
| 10–20s | Fault active, original samples time out | “The database traffic stalls. Every observed request hits the deadline.” |
| 20–30s | Diagnosis and patch tab | “Source inspection and recorded evidence point to a missing deadline. A candidate adds a bounded timeout and a predictable 503.” |
| 30–40s | Replay, latency comparison, verified outcome | “The same failure now returns in about a quarter second. Healthy requests and recovery still pass.” |
| 40–45s | Export report | “A tested patch. A reproducible experiment. Evidence you can inspect.” |

Disclose the mode on screen. Without configured credentials, call this deterministic diagnosis, not an LLM run. A graceful 503 does not mean the database request succeeded. Use the current report's measured latency rather than a prerecorded number.
