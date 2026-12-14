'use client';
import {useEffect, useState} from 'react';
import {api} from '@/lib/api';
import type {DeploymentSnapshot} from '@/lib/deployment';
import {Button, ErrorState, LoadingBlock, Panel} from '@/components/ui';

export function Deployment(){
  const [data,setData]=useState<DeploymentSnapshot|null>(null),[error,setError]=useState(''),[notice,setNotice]=useState('');
  async function load(){setData(null);setError('');try{setData(await api.deployment());}catch(error){setError(error instanceof Error?error.message:'Deployment check failed');}}
  useEffect(()=>{void load();},[]);
  return <Panel title="Deployment and system" action={<Button variant="secondary" onClick={()=>void load()}>Check again</Button>}>
    <p className="stat-note">Read-only administrator checks do not trigger collection, migrations, model calls, or restarts. Missing version information means package metadata was not provided; no version is inferred.</p>
    {error?<ErrorState message={error} onRetry={()=>void load()}/>:!data?<LoadingBlock/>:<>
      <dl>{[['Running / installed version',`${data.running_version??'Unknown'} / ${data.installed_version??'Unknown'}`],['Deployment mode',data.mode],['Database',data.database],['Migration revisions',data.migration?.join(', ')??'Unknown'],['Queue',data.queue?Object.entries(data.queue).map(([key,value])=>`${key}: ${value}`).join('; '):'Unknown'],['Artifact directory',data.storage.exists?'Present':'Missing or inaccessible'],['Disk available',data.storage.disk?`${(data.storage.disk.free_bytes/1024**3).toFixed(1)} GiB`:'Unknown'],['Worker',data.worker.reason],['Scheduler',data.scheduler.reason],['Backup',data.backup.reason]].map(([key,value])=><div key={key} style={{padding:'10px 0',borderBottom:'1px solid var(--border)'}}><dt>{key}</dt><dd style={{margin:'6px 0',overflowWrap:'anywhere'}}>{value}</dd></div>)}</dl>
      {!data.checks_complete&&<p role="alert">Database, migration, or queue checks are incomplete. Inspect API logs on the service host; partial readability does not establish overall readiness.</p>}
      <details><summary>Maintenance examples (replace instance paths first)</summary><p>Run commands on the service host. For multiple instances, use the same Compose project as at startup. Stop application writers before backup and retain the database. Never run down -v.</p>{Object.entries(data.commands).map(([key,command])=><div key={key}><h3>{({doctor:'Deployment preflight',logs:'Logs',backup:'Offline backup'} as Record<string,string>)[key]??key}</h3><pre style={{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}}>{command}</pre><Button variant="secondary" onClick={async()=>{try{await navigator.clipboard.writeText(command);setNotice('Command example copied. Verify its paths; nothing has been executed.');}catch{setNotice('Could not copy. Select the command manually.');}}}>Copy example</Button></div>)}</details>
      <p className="stat-note">Observed: {data.observed_at}. Health checks do not establish model availability, output delivery, or backup recoverability.</p>
    </>}
    <p role="status">{notice}</p>
  </Panel>;
}
