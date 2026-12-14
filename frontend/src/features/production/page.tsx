'use client';

import { RefreshCcw } from 'lucide-react';
import { Button, ErrorState, LoadingBlock } from '@/components/ui';
import { usePolling } from '@/components/polling';
import { productionConfig } from './config';
import { ContentBoard } from './ContentBoard';
import { TaskBoard } from './TaskBoard';
import { useProductionData } from './useProductionData';
import styles from './feature.module.css';

export default function ProductionFeaturePage() {
  const data = useProductionData();
  usePolling(data.load, 15000, true);
  const attentionCount = data.jobs.filter(job => ['failed', 'blocked'].includes(job.status)).length;
  const showTasks = () => data.setView('tasks');

  return <div className={`page ${styles.page}`}>
    <header className="page-header"><div><p className="eyebrow">Workspace / {productionConfig.title}</p><h1>{productionConfig.title}</h1><p className="lede">{productionConfig.description}</p></div><Button variant="secondary" onClick={data.load}><RefreshCcw size={15} />Refresh status</Button></header>
    <div className={styles.viewTabs} aria-label="Production views" role="tablist" onKeyDown={event => { if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return; event.preventDefault(); const next = event.key === 'Home' ? 'content' : event.key === 'End' ? 'tasks' : data.view === 'content' ? 'tasks' : 'content'; data.setView(next); event.currentTarget.querySelector<HTMLButtonElement>(`#production-tab-${next}`)?.focus(); }}>
      <button id="production-tab-content" className={`${styles.viewTab} ${data.view === 'content' ? styles.active : ''}`} role="tab" tabIndex={data.view === 'content' ? 0 : -1} aria-selected={data.view === 'content'} aria-controls="production-content" onClick={() => data.setView('content')}>Content production</button>
      <button id="production-tab-tasks" className={`${styles.viewTab} ${data.view === 'tasks' ? styles.active : ''}`} role="tab" tabIndex={data.view === 'tasks' ? 0 : -1} aria-selected={data.view === 'tasks'} aria-controls="production-tasks" onClick={showTasks}>Background tasks{attentionCount > 0 && <span className={styles.attentionCount}>{attentionCount}</span>}</button>
    </div>
    {data.error && <ErrorState message={data.error} onRetry={data.load} />}
    {data.loading ? <LoadingBlock /> : data.view === 'content' ? <>{attentionCount > 0 && <button type="button" className={styles.attentionEntry} onClick={showTasks}><span><strong>{attentionCount} background tasks need attention</strong><small>Failed or configuration-blocked tasks are never hidden automatically</small></span><span>View tasks →</span></button>}<ContentBoard events={data.events} eventTotal={data.eventTotal} config={productionConfig} /></> : <TaskBoard jobs={data.jobs} jobTotal={data.jobTotal} retrying={data.retrying} onRetry={data.retry} config={productionConfig} />}
  </div>;
}
