'use client';

import Link from 'next/link';
import { Clock3, Factory, RefreshCcw } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api, ApiError } from '@/lib/api';
import type { EventItem, Job } from '@/lib/types';
import { formatDate } from '@/lib/format';
import { Button, EmptyState, ErrorState, LoadingBlock, StatusBadge } from '@/components/ui';
import { usePolling } from '@/components/polling';

const stages = [
  { key: 'selection', label: '待选题 / 已认领', states: ['observing', 'candidate', 'notified', 'claimed'] },
  { key: 'research', label: '研究中', states: ['researching'] },
  { key: 'content', label: '制作中', states: ['producing'] },
  { key: 'recording', label: '待录制', states: ['ready'] },
  { key: 'published', label: '已发布', states: ['published'] },
];
const jobGroups = [
  { key: 'waiting', label: '等待执行', states: ['queued', 'retry_wait'] },
  { key: 'running', label: '执行中', states: ['running'] },
  { key: 'complete', label: '已完成', states: ['succeeded'] },
  { key: 'attention', label: '需要处理', states: ['failed', 'blocked'] },
];

type ProductionView = 'content' | 'tasks';

export default function ProductionPage() {
  const [view, setView] = useState<ProductionView>('content');
  const [jobs, setJobs] = useState<Job[]>([]);
  const [events, setEvents] = useState<EventItem[]>([]);
  const [eventTotal, setEventTotal] = useState(0);
  const [jobTotal, setJobTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [retrying, setRetrying] = useState('');
  const mountedRef = useRef(false);
  const requestVersionRef = useRef(0);

  const load = useCallback(async () => {
    const requestVersion = ++requestVersionRef.current;
    try {
      const [tasks, eventData] = await Promise.all([api.jobs(), api.events('sort=updated_at&limit=100')]);
      if (!mountedRef.current || requestVersion !== requestVersionRef.current) return;
      setJobs(tasks.items || []);
      setJobTotal(tasks.total ?? tasks.items.length);
      setEvents(eventData.items || []);
      setEventTotal(eventData.total);
      setError('');
    } catch (err) {
      if (mountedRef.current && requestVersion === requestVersionRef.current) setError(err instanceof ApiError ? err.message : '读取生产状态失败。');
    } finally {
      if (mountedRef.current && requestVersion === requestVersionRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    void load();
    return () => {
      mountedRef.current = false;
      requestVersionRef.current += 1;
    };
  }, [load]);

  usePolling(load, 15000, true);

  async function retry(id: string) {
    setRetrying(id);
    try {
      await api.retryJob(id);
      await load();
    } catch (err) {
      if (mountedRef.current) setError(err instanceof ApiError ? err.message : '重试失败。');
    } finally {
      if (mountedRef.current) setRetrying('');
    }
  }

  const attentionCount = useMemo(() => jobs.filter(job => ['failed', 'blocked'].includes(job.status)).length, [jobs]);
  const showTasks = () => setView('tasks');

  return <div className="page production-page">
    <header className="page-header production-header"><div><p className="eyebrow">工作台 / 生产看板</p><h1>生产看板</h1><p className="lede">从选题到交付，跟进每条内容的制作进度。</p></div><Button variant="secondary" onClick={load}><RefreshCcw size={15} />刷新状态</Button></header>
    <div className="production-view-tabs" aria-label="生产视图" role="tablist" onKeyDown={event => {
      if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
      event.preventDefault();
      const next = event.key === 'Home' ? 'content' : event.key === 'End' ? 'tasks' : view === 'content' ? 'tasks' : 'content';
      setView(next);
      event.currentTarget.querySelector<HTMLButtonElement>(`#production-tab-${next}`)?.focus();
    }}>
      <button id="production-tab-content" className={`production-view-tab ${view === 'content' ? 'active' : ''}`} role="tab" tabIndex={view === 'content' ? 0 : -1} aria-selected={view === 'content'} aria-controls="production-content" onClick={() => setView('content')}>内容生产</button>
      <button id="production-tab-tasks" className={`production-view-tab ${view === 'tasks' ? 'active' : ''}`} role="tab" tabIndex={view === 'tasks' ? 0 : -1} aria-selected={view === 'tasks'} aria-controls="production-tasks" onClick={showTasks}>后台任务{attentionCount > 0 && <span className="production-attention-count">{attentionCount}</span>}</button>
    </div>
    {error && <ErrorState message={error} onRetry={load} />}
    {loading ? <LoadingBlock /> : view === 'content' ? <section id="production-content" className="production-view" role="tabpanel" aria-label="内容生产">
      {attentionCount > 0 && <button type="button" className="production-attention-entry" onClick={showTasks}><span><strong>{attentionCount} 项后台任务需要处理</strong><small>失败或配置阻塞的任务不会自动隐藏</small></span><span>查看任务 →</span></button>}
      <h2>事件生产线</h2><p className="stat-note">显示最近更新的 {events.length} / {eventTotal} 个事件；归档事件请在雷达筛选。</p>
      {!events.length ? <EmptyState icon={<Factory size={24} />} title="还没有制作选题" body="采集并确认一个事件后，在这里跟踪研究、制作、录制与发布。" /> :
        <div className="board-columns production-board">
          {stages.map(stage => <section className="board-column production-column" key={stage.key}><div className="column-heading"><h3>{stage.label}</h3><span className="count">{events.filter(item => stage.states.includes(item.status)).length}</span></div>{events.filter(item => stage.states.includes(item.status)).map(item => <article className="job-card production-event-card" key={item.id}><StatusBadge status={item.status} /><Link href={`/events/${item.id}`}><b>{item.title}</b></Link><p>{item.score == null ? '分数未知' : `${Math.round(item.score)} 分`} · {item.article_count ?? 0} 条来源</p><small>{formatDate(item.updated_at, true)}</small></article>)}</section>)}
        </div>}
    </section> : <section id="production-tasks" className="production-view production-tasks-view" role="tabpanel" aria-label="后台任务">
      <h2>后台任务</h2><p className="stat-note">最近 {jobs.length} / {jobTotal} 项任务。失败和配置阻塞任务保留在这里，可在修复配置后明确重试。</p>
      {!jobs.length ? <EmptyState title="还没有后台任务" body="采集、认领和渲染操作会创建真实任务。" /> :
        <div className="board-columns production-board">
          {jobGroups.map(group => <section className={`board-column production-column ${group.key === 'attention' && attentionCount ? 'production-attention-column' : ''}`} key={group.key}><div className="column-heading"><h3>{group.label}</h3><span className="count">{jobs.filter(job => group.states.includes(job.status)).length}</span></div>{jobs.filter(job => group.states.includes(job.status)).map(job => <article className={`job-card production-task-card ${['failed', 'blocked'].includes(job.status) ? 'production-task-attention' : ''}`} key={job.id}><StatusBadge status={job.status} /><b>{job.kind}</b><p>{job.error || (job.status === 'succeeded' ? '任务执行完成；业务进度请看对应事件。' : '任务尚未完成。')}</p>{job.event_id && <Link href={`/events/${job.event_id}`}>查看事件与产物 →</Link>}<div className="job-card-footer"><span><Clock3 size={11} />{formatDate(job.updated_at || job.created_at, true)}</span>{['failed', 'blocked'].includes(job.status) && <Button variant="secondary" loading={retrying === job.id} onClick={() => retry(job.id)}>重试</Button>}</div></article>)}</section>)}
        </div>}
    </section>}
  </div>;
}
