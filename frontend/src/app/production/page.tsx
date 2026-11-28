'use client';

import Link from 'next/link';
import { Clock3, Factory, RefreshCcw } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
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

export default function ProductionPage() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [events, setEvents] = useState<EventItem[]>([]);
  const [eventTotal, setEventTotal] = useState(0);
  const [jobTotal, setJobTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [retrying, setRetrying] = useState('');
  const load = useCallback(async () => {
    try {
      const [tasks, eventData] = await Promise.all([api.jobs(), api.events('sort=updated_at&limit=100')]);
      setJobs(tasks.items || []); setJobTotal(tasks.total ?? tasks.items.length);
      setEvents(eventData.items || []); setEventTotal(eventData.total); setError('');
    } catch (err) { setError(err instanceof ApiError ? err.message : '读取生产状态失败。'); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { load(); }, [load]);
  usePolling(load, 15000, true);
  async function retry(id: string) {
    setRetrying(id);
    try { await api.retryJob(id); await load(); }
    catch (err) { setError(err instanceof ApiError ? err.message : '重试失败。'); }
    finally { setRetrying(''); }
  }
  return <div className="page">
    <header className="page-header"><div><p className="eyebrow">工作台 / 生产看板</p><h1>生产看板</h1>
      <p className="lede">事件生产阶段与后台执行状态分开显示，不把“任务结束”当作“视频已发布”。</p></div>
      <Button variant="secondary" onClick={load}><RefreshCcw size={15} />刷新状态</Button></header>
    {error && <ErrorState message={error} onRetry={load} />}
    {loading ? <LoadingBlock /> : <>
      <h2>事件生产线</h2><p className="stat-note">显示最近更新的 {events.length} / {eventTotal} 个事件；归档事件请在雷达筛选。</p>
      {!events.length ? <EmptyState icon={<Factory size={24} />} title="还没有制作选题" body="采集并确认一个事件后，在这里跟踪研究、制作、录制与发布。" /> :
        <div className="board-columns" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))' }}>
          {stages.map(stage => <section className="board-column" key={stage.key}>
            <div className="column-heading"><h3>{stage.label}</h3><span className="count">{events.filter(item => stage.states.includes(item.status)).length}</span></div>
            {events.filter(item => stage.states.includes(item.status)).map(item => <article className="job-card" key={item.id}>
              <StatusBadge status={item.status} /><Link href={`/events/${item.id}`}><b>{item.title}</b></Link>
              <p>{item.score == null ? '分数未知' : `${Math.round(item.score)} 分`} · {item.article_count ?? 0} 条来源</p>
              <small>{formatDate(item.updated_at, true)}</small></article>)}
          </section>)}
        </div>}
      <h2 style={{ marginTop: 28 }}>后台任务</h2><p className="stat-note">最近 {jobs.length} / {jobTotal} 项任务。缺少配置与失败任务可在修复配置后明确重试。</p>
      {!jobs.length ? <EmptyState title="还没有后台任务" body="采集、认领和渲染操作会创建真实任务。" /> :
        <div className="board-columns" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))' }}>
          {jobGroups.map(group => <section className="board-column" key={group.key}>
            <div className="column-heading"><h3>{group.label}</h3><span className="count">{jobs.filter(job => group.states.includes(job.status)).length}</span></div>
            {jobs.filter(job => group.states.includes(job.status)).map(job => <article className="job-card" key={job.id}>
              <StatusBadge status={job.status} /><b>{job.kind}</b>
              <p>{job.error || (job.status === 'succeeded' ? '任务执行完成；业务进度请看对应事件。' : '任务尚未完成。')}</p>
              {job.event_id && <Link href={`/events/${job.event_id}`}>查看事件与产物 →</Link>}
              <div className="job-card-footer"><span><Clock3 size={11} />{formatDate(job.updated_at || job.created_at, true)}</span>
                {['failed', 'blocked'].includes(job.status) && <Button variant="secondary" loading={retrying === job.id} onClick={() => retry(job.id)}>重试</Button>}
              </div></article>)}
          </section>)}
        </div>}
    </>}
  </div>;
}
