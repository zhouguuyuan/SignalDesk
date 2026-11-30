'use client';

import Link from 'next/link';
import { Plus, SlidersHorizontal, Sparkles } from 'lucide-react';
import { Button, EmptyState, ErrorState, LoadingBlock, Panel } from '@/components/ui';
import { usePolling } from '@/components/polling';
import { radarConfig } from './config';
import { EventTable } from './EventTable';
import { RadarFilters } from './RadarFilters';
import { useRadarData } from './useRadarData';
import styles from './feature.module.css';

const sortLabels: Record<string, string> = { interest: '团队兴趣优先（服务端排序）', score: '事件分数从高到低', updated_at: '最近更新优先', first_seen_at: '首次发现优先' };

export default function RadarFeaturePage() {
  const data = useRadarData();
  usePolling(data.load, 30000, true);
  const emptyTitle = data.hasFilters ? '没有匹配的事件' : '还没有可显示的事件';
  const emptyBody = data.hasFilters ? '试试减少筛选条件，或重置筛选查看全部事件。' : '目前没有符合团队兴趣和重大价值门槛的事件。可切换全部历史查看未入选内容。';

  return <div className={`page ${styles.page}`}>
    <header className="page-header"><div><p className="eyebrow">工作台 / {radarConfig.title}</p><h1>{radarConfig.title}</h1><p className="lede">{radarConfig.description}</p></div><div className="header-actions"><Link href="/settings" className="button button-secondary"><SlidersHorizontal size={15} />来源与标签</Link><Link href="/production" className="button button-primary"><Plus size={15} />生产队列</Link></div></header>
    <RadarFilters {...data} />
    {data.error ? <ErrorState message={data.error} onRetry={data.load} /> : data.loading ? <LoadingBlock /> : <div className={styles.layout}><Panel title="事件流" action={<span className={styles.sortDescription}>{sortLabels[data.sort]} · 30 秒刷新</span>}>{data.events.length === 0 ? <EmptyState icon={<Sparkles size={24} />} title={emptyTitle} body={emptyBody} /> : <EventTable events={data.events} config={radarConfig} role={data.role} busy={data.busy} onVote={data.vote} />}</Panel></div>}
  </div>;
}
