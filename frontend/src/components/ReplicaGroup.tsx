import { Box, LoaderCircle, LogOut, Layers } from 'lucide-react';

export default function ReplicaGroup({ data }: { data: any }) {
  const active = data.replicas || 1;
  const desired = data.pending_replicas ?? active;
  const starting = Math.max(0, desired - active);
  const draining = Math.max(0, active - desired);
  const total = Math.max(active, desired);
  const shown = Math.min(total, 12);
  return <section className="replica-enclosure" aria-label={`${data.label} instances`}>
    <div className="group-policy"><Layers size={15}/><b>Auto scaling group</b><span>Min {data.min_replicas ?? 1} / Max {data.max_replicas ?? 10}</span></div>
    <div className="group-summary"><b>{active} running</b>{starting > 0 && <span>{starting} starting</span>}{draining > 0 && <span>{draining} scheduled for removal</span>}<small>Target {Math.round((data.target_utilization ?? .7) * 100)}% utilization</small></div>
    <div className="replica-grid">
      {Array.from({length: shown}, (_, i) => {
        const state = i >= active ? 'starting' : i >= desired ? 'draining' : 'running';
        const Icon = state === 'starting' ? LoaderCircle : state === 'draining' ? LogOut : Box;
        return <div key={i} className={`replica-instance ${state}`} aria-label={`Instance ${i+1}: ${state}`}>
          <Icon size={22}/><strong>{data.catalog?.name || 'Compute'} <span>#{String(i+1).padStart(2,'0')}</span></strong>
          <span className="replica-state">{state === 'starting' ? 'Starting' : state === 'draining' ? 'Scale-in pending' : 'Running'}</span>
          <small>{state === 'starting' ? 'Not serving traffic yet' : `${Number(data.capacity).toLocaleString()} req/s capacity`}</small>
        </div>;
      })}
    </div>
    {total > shown && <p className="replica-overflow">+ {total - shown} more instances · {active} running / {starting} starting in total</p>}
    <p className="group-caption">Instances share the modeled group workload. Health below describes the group response.</p>
  </section>;
}
