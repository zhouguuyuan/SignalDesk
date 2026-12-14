import Link from 'next/link';
import { History } from 'lucide-react';
import type { EventDetail } from '@/lib/types';
import { formatDate, formatScore } from '@/lib/format';
import { Button, Panel, StatusBadge } from '@/components/ui';
import styles from './feature.module.css';

export function EventSidebar({ data, onAction, showScoreHistory }: { data: EventDetail; onAction: (name: string, jobId?: string) => void; showScoreHistory: boolean }) {
  const { event, snapshots = [], project, plan, artifacts = [], jobs = [] } = data;
  const maxSnapshot = Math.max(...snapshots.map(item => item.score || 0), 1);
  return <aside className="detail-side">
    {showScoreHistory && <Panel title="Score history" action={<History size={16} color="var(--muted)" />}>{snapshots.length ? <><div className={styles.historyChart}>{snapshots.map(snapshot => <div className={styles.historyBar} key={snapshot.id} style={{ height: `${Math.max(8, ((snapshot.score || 0) / maxSnapshot) * 100)}%` }} title={`${formatScore(snapshot.score)} · ${formatDate(snapshot.created_at, true)}`}><span>{formatDate(snapshot.created_at)}</span></div>)}</div><p className="stat-note" style={{ marginTop: 28 }}>Each bar represents a score snapshot. Unknown scores remain empty and do not contribute to bar height.</p></> : <div className="empty-state"><p>No historical snapshots</p></div>}</Panel>}
    <Panel title="Workflow"><div className={styles.jobList}>{jobs.length ? jobs.map(job => <div className="job-item" key={job.id}><div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}><b style={{ fontSize: 12 }}>{job.kind}</b><StatusBadge status={job.status} /></div><p className="stat-note">{job.kind === 'align' ? `Attempts: ${job.attempts || 0}` : (job.error || `Attempts: ${job.attempts || 0}`)}</p>{['failed', 'blocked'].includes(job.status) && <Button variant="secondary" onClick={() => onAction(`job-${job.id}`, job.id)}>Retry</Button>}</div>) : <p className="stat-note">No task records yet</p>}</div></Panel>
    <Panel title="Content project"><div className="mini-stat"><div><strong>{project?.current_version ?? '—'}</strong><small>Current version</small></div>{plan && <span className="status-badge status-ready"><span className="status-dot" />Scenes ready</span>}</div>{project ? <Link href={`/factory/${project.id}?event=${event.id}`} className="button button-primary" style={{ marginTop: 14, width: '100%' }}>Open content studio</Link> : <p className="stat-note" style={{ marginTop: 8 }}>A content project can be created after the research report is complete.</p>}</Panel>
    {artifacts.length > 0 && <Panel title="Generated files"><div className={styles.artifactList}>{artifacts.map(artifact => <div className={styles.artifactRow} key={artifact.id}><span>{artifact.kind}{artifact.stale && <small style={{ color: 'var(--amber)', marginLeft: 6 }}>Older version</small>}</span><Link href={`/api/artifacts/${artifact.id}/download`} className="button button-ghost">Download</Link></div>)}</div></Panel>}
  </aside>;
}
