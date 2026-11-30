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
  return <section id="production-tasks" className={`${styles.view} ${styles.tasksView}`} role="tabpanel" aria-label="后台任务">
    <h2>{config.taskHeading}</h2><p className="stat-note">最近 {jobs.length} / {jobTotal} 项任务。失败和配置阻塞任务保留在这里，可在修复配置后明确重试。</p>
    {!jobs.length ? <EmptyState title="还没有后台任务" body="采集、认领和渲染操作会创建真实任务。" /> : <div className={styles.board}>{groups.map(group => { const groupJobs = itemsForGroup(jobs, group, groups); const attention = group.key === 'attention' && groupJobs.length > 0; return <section className={`${styles.column} ${attention ? styles.attentionColumn : ''}`} key={group.key}><div className={styles.columnHeading}><h3>{group.label}</h3><span className={styles.count}>{groupJobs.length}</span></div>{groupJobs.map(job => { const needsAttention = ['failed', 'blocked'].includes(job.status); return <article className={`${styles.card} ${needsAttention ? styles.taskAttention : ''}`} key={job.id}><StatusBadge status={job.status} /><b>{job.kind}</b><p>{job.error || (job.status === 'succeeded' ? '任务执行完成；业务进度请看对应事件。' : '任务尚未完成。')}</p>{job.event_id && <Link href={`/events/${job.event_id}`}>查看事件与产物 →</Link>}<div className={styles.cardFooter}><span><Clock3 size={11} />{formatDate(job.updated_at || job.created_at, true)}</span>{needsAttention && <Button variant="secondary" loading={retrying === job.id} onClick={() => onRetry(job.id)}>重试</Button>}</div></article>; })}</section>; })}</div>}
  </section>;
}
