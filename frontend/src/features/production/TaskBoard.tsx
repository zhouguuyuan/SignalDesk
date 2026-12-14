'use client';

import Link from 'next/link';
import { Clock3 } from 'lucide-react';
import { Button, EmptyState, StatusBadge } from '@/components/ui';
import { formatDate } from '@/lib/format';
import type { Job } from '@/lib/types';
import { getTaskGroups, itemsForGroup, type ProductionConfig } from './config';
import styles from './feature.module.css';

type TaskBoardProps = { jobs: Job[]; jobTotal: number; retrying: string; onRetry: (id: string) => void; config: ProductionConfig };

export function TaskBoard({ jobs, jobTotal, retrying, onRetry, config }: TaskBoardProps) {
  const groups = getTaskGroups(config);
  return <section id="production-tasks" className={`${styles.view} ${styles.tasksView}`} role="tabpanel" aria-label="Background tasks">
    <h2>{config.taskHeading}</h2><p className="stat-note">Showing {jobs.length} of {jobTotal} recent tasks. Failed and configuration-blocked tasks remain visible and can be explicitly retried after configuration is fixed.</p>
    {!jobs.length ? <EmptyState title="No background tasks yet" body="Collection, claiming, and rendering create actual tasks." /> : <div className={styles.board}>{groups.map(group => { const groupJobs = itemsForGroup(jobs, group, groups); const attention = group.key === 'attention' && groupJobs.length > 0; return <section className={`${styles.column} ${attention ? styles.attentionColumn : ''}`} key={group.key}><div className={styles.columnHeading}><h3>{group.label}</h3><span className={styles.count}>{groupJobs.length}</span></div>{groupJobs.map(job => { const needsAttention = ['failed', 'blocked'].includes(job.status); return <article className={`${styles.card} ${needsAttention ? styles.taskAttention : ''}`} key={job.id}><StatusBadge status={job.status} /><b>{job.kind}</b><p>{job.error || (job.status === 'succeeded' ? 'Task execution completed; see the linked event for story progress.' : 'The task has not completed yet.')}</p>{job.event_id && <Link href={`/events/${job.event_id}`}>View event and artifacts →</Link>}<div className={styles.cardFooter}><span><Clock3 size={11} />{formatDate(job.updated_at || job.created_at, true)}</span>{needsAttention && <Button variant="secondary" loading={retrying === job.id} onClick={() => onRetry(job.id)}>Retry</Button>}</div></article>; })}</section>; })}</div>}
  </section>;
}
