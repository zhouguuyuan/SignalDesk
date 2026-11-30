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
    {showScoreHistory && <Panel title="传播历史" action={<History size={16} color="var(--muted)" />}>{snapshots.length ? <><div className={styles.historyChart}>{snapshots.map(snapshot => <div className={styles.historyBar} key={snapshot.id} style={{ height: `${Math.max(8, ((snapshot.score || 0) / maxSnapshot) * 100)}%` }} title={`${formatScore(snapshot.score)} · ${formatDate(snapshot.created_at, true)}`}><span>{formatDate(snapshot.created_at)}</span></div>)}</div><p className="stat-note" style={{ marginTop: 28 }}>每根柱代表一次评分快照。未知分数保留为空，不计入高度。</p></> : <div className="empty-state"><p>暂无历史快照</p></div>}</Panel>}
    <Panel title="工作流"><div className={styles.jobList}>{jobs.length ? jobs.map(job => <div className="job-item" key={job.id}><div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}><b style={{ fontSize: 12 }}>{job.kind}</b><StatusBadge status={job.status} /></div><p className="stat-note">{job.kind === 'align' ? `尝试 ${job.attempts || 0} 次` : (job.error || `尝试 ${job.attempts || 0} 次`)}</p>{['failed', 'blocked'].includes(job.status) && <Button variant="secondary" onClick={() => onAction(`job-${job.id}`, job.id)}>重试</Button>}</div>) : <p className="stat-note">暂无任务记录</p>}</div></Panel>
    <Panel title="内容项目"><div className="mini-stat"><div><strong>{project?.current_version ?? '—'}</strong><small>当前版本</small></div>{plan && <span className="status-badge status-ready"><span className="status-dot" />已有分镜</span>}</div>{project ? <Link href={`/factory/${project.id}?event=${event.id}`} className="button button-primary" style={{ marginTop: 14, width: '100%' }}>打开内容工厂</Link> : <p className="stat-note" style={{ marginTop: 8 }}>研究报告完成后可创建内容项目。</p>}</Panel>
    {artifacts.length > 0 && <Panel title="已生成文件"><div className={styles.artifactList}>{artifacts.map(artifact => <div className={styles.artifactRow} key={artifact.id}><span>{artifact.kind}{artifact.stale && <small style={{ color: 'var(--amber)', marginLeft: 6 }}>旧版本</small>}</span><Link href={`/api/artifacts/${artifact.id}/download`} className="button button-ghost">下载</Link></div>)}</div></Panel>}
  </aside>;
}
