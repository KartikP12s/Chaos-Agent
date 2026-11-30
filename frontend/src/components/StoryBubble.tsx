import { CheckCircle2, TriangleAlert, OctagonX, Pause, Play, ArrowRight } from 'lucide-react';

export default function StoryBubble({ data }: { data: any }) {
  const healthy = data.state === 'healthy';
  const failed = data.state === 'failed';
  const Icon = healthy ? CheckCircle2 : failed ? OctagonX : TriangleAlert;
  const capacity = data.capacity_total ?? data.capacity * data.replicas;
  const overloaded = data.rps > capacity;
  const injected = data.story.kind === 'injection';
  const recovery = data.tick >= data.story.recoveryAt;
  const title = data.tick < (data.story.baselineUntil ?? 3) ? 'Before the fault' : injected ? `${data.story.faultName} hits here` : recovery ? 'Checking recovery' : healthy ? 'This service is holding up' : 'The impact reaches this service';
  const outcome = healthy
    ? `Still healthy: ${Math.round(data.rps).toLocaleString()} requests/s, ${(data.error * 100).toFixed(1)}% errors, ${Math.round(data.latency)} ms response time.`
    : `${failed ? 'Failing' : 'Degraded'}: ${(data.error * 100).toFixed(1)}% of modeled requests fail; response time is ${Math.round(data.latency).toLocaleString()} ms. ${data.reason}.`;
  const advice = data.mechanism_advice || (data.pending_replicas > data.replicas
    ? `Capacity is starting: ${data.replicas} → ${data.pending_replicas} replicas. Watch whether the next tier can handle the extra traffic.`
    : overloaded
      ? data.autoscale ? 'Consider a higher replica limit or earlier scaling. Add an ingress rate limit to bound attack traffic and spend.' : 'Consider autoscaling or more capacity, plus an ingress rate limit to bound attack traffic and spend.'
      : !healthy && data.fault === 'latency' ? 'Consider a timeout budget and a fallback for slow dependencies. Retrying can add more load.'
      : !healthy && data.fault === 'throttle' ? 'Consider backoff with jitter and queueing; immediate retries can worsen throttling.'
      : !healthy ? 'Consider an independent failover path and a circuit-breaker fallback. More replicas alone may not fix a shared dependency failure.'
      : recovery ? 'Recovery is healthy in this frame. Check cooldown and remaining replica costs before declaring the experiment complete.'
      : 'No failure here in this frame. Keep headroom and check downstream capacity before raising the traffic limit.');
  return <aside className={`story-bubble ${data.state} nodrag nopan`} aria-label={`Story for ${data.label}`} onClick={e => e.stopPropagation()}>
    <div className="story-eyebrow">STEP {data.story.number} / {data.story.total} · +{data.tick}s <span><Icon size={14}/>{healthy ? 'HEALTHY' : failed ? 'FAILING' : 'DEGRADED'}</span></div>
    <h3>{title}</h3><strong className="story-service">{data.label}</strong>
    {injected && <p>The selected fault is now applied to this service. Follow its modeled response below.</p>}
    {data.story.kind === 'visit' && <p>Checking the next connected service. Connections show dependencies; this check does not assume they all fail.</p>}
    {data.mechanism_story && <p className="mechanism-story">{data.mechanism_story}</p>}
    <p className="story-outcome"><Icon size={18}/><span>{outcome}</span></p>
    <div className="story-advice"><b>{healthy ? 'What to watch' : 'Possible improvement'}</b><p>{advice}</p></div>
    {data.diagnostic && <div className="story-advice"><b>{data.diagnostic.failures?.length ? "Recorded local failure · separate run" : "Application investigation"}</b><p>{data.diagnostic.error || data.diagnostic.failures?.[0]?.explanation || (data.diagnostic.findings?.[0] ? `${data.diagnostic.findings[0].file}:${data.diagnostic.findings[0].line} — ${data.diagnostic.findings[0].hypothesis}` : "No supported source pattern found; inspect the request evidence.")}</p><small>{data.diagnostic.requests?.length || 0} source-matched local requests. Source hypotheses are not confirmed causes.</small></div>}
    {data.investigate && <button className="code-node-badge" onClick={data.investigate}>Investigate this application</button>}
    <footer><button onClick={data.story.toggle} aria-label={data.playing ? 'Pause story' : 'Resume story'}>{data.playing ? <Pause size={14}/> : <Play size={14}/>} {data.playing ? 'Pause to read' : 'Resume'}</button><button onClick={data.story.next} disabled={data.story.last}>Next service <ArrowRight size={14}/></button></footer>
  </aside>;
}
