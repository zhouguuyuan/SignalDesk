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

const sortLabels: Record<string, string> = { interest: 'Team interest first (server-side ranking)', score: 'Highest event score first', updated_at: 'Most recently updated first', first_seen_at: 'Most recently discovered first' };

export default function RadarFeaturePage() {
  const data = useRadarData();
  usePolling(data.load, 30000, true);
  const emptyTitle = data.hasFilters ? 'No matching events' : 'No events to display yet';
  const emptyBody = data.hasFilters ? 'Use fewer filters or reset them to view all events.' : 'No events currently meet the team interest and significance thresholds. Switch to all history to see unselected content.';

  return <div className={`page ${styles.page}`}>
    <header className="page-header"><div><p className="eyebrow">Workspace / {radarConfig.title}</p><h1>{radarConfig.title}</h1><p className="lede">{radarConfig.description}</p></div><div className="header-actions"><Link href="/settings" className="button button-secondary"><SlidersHorizontal size={15} />Sources and tags</Link><Link href="/production" className="button button-primary"><Plus size={15} />Production queue</Link></div></header>
    <RadarFilters {...data} />
    {data.error ? <ErrorState message={data.error} onRetry={data.load} /> : data.loading ? <LoadingBlock /> : <div className={styles.layout}><Panel title="Event feed" action={<span className={styles.sortDescription}>{sortLabels[data.sort]} · Refreshes every 30 seconds</span>}>{data.events.length === 0 ? <EmptyState icon={<Sparkles size={24} />} title={emptyTitle} body={emptyBody} /> : <EventTable events={data.events} config={radarConfig} role={data.role} busy={data.busy} onVote={data.vote} />}</Panel></div>}
  </div>;
}
