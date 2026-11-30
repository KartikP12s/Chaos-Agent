export type CodeRow = {scenario:string;outcome:string;result?:unknown;error?:string;traceback?:string;elapsed_ms:number};
export type CodeAttachment = {name:string;source:string;recording?:{rows:CodeRow[];source_hash:string;recorded_at:string;limitations:string}};
export default function CodeReplay({replay}: {replay:any}) {
 const row:CodeRow=replay.attachment.recording.rows[replay.index];
 return <aside className={`story-bubble code-replay nodrag nopan ${row.outcome==='raised'?'failed':''}`} aria-label="Recorded code story" onClick={e=>e.stopPropagation()}>
 <div className="story-eyebrow">LOCAL CODE RECORDING · {replay.index+1}/{replay.attachment.recording.rows.length}</div>
 <h3>{row.scenario}</h3><strong>{replay.attachment.name}</strong>
 <p>{row.outcome==='raised'?'The application raised an exception.':'The application returned a value. This alone does not establish business correctness.'}</p>
 <pre>{row.outcome==='raised'?row.error:JSON.stringify(row.result,null,2)}</pre>
 <small>{row.elapsed_ms} ms · local function elapsed time</small>
 {row.traceback&&<details><summary>Source traceback</summary><pre>{row.traceback}</pre></details>}
 <p>Recorded fault inputs, not cloud faults. Other services were not executed or measured.</p>
 <details><summary>Recording provenance</summary><small>{replay.attachment.recording.recorded_at}<br/>SHA-256: {replay.attachment.recording.source_hash}</small></details>
 <footer><button disabled={!replay.index} onClick={replay.previous}>Previous</button><button onClick={replay.close}>Close replay</button><button disabled={replay.index===replay.attachment.recording.rows.length-1} onClick={replay.next}>Next result</button></footer>
 </aside>;
}
