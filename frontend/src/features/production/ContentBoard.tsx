'use client';

import Link from 'next/link';
import { Factory } from 'lucide-react';
import { EmptyState, StatusBadge } from '@/components/ui';
import { formatDate } from '@/lib/format';
import type { EventItem } from '@/lib/types';
import { getEventStages, type ProductionConfig } from './config';
import styles from './feature.module.css';

type ContentBoardProps = { events: EventItem[]; eventTotal: number; config: ProductionConfig };

export function ContentBoard({ events, eventTotal, config }: ContentBoardProps) {
  const stages = getEventStages(config);
  return <section id="production-content" className={styles.view} role="tabpanel" aria-label="Content production">
    <h2>{config.contentHeading}</h2><p className="stat-note">Showing {events.length} of {eventTotal} recently updated events. Use radar filters to find archived events.</p>
    {!events.length ? <EmptyState icon={<Factory size={24} />} title="No stories in production yet" body="Collect and confirm an event, then track research, production, recording, and publication here." /> : <div className={styles.board}>{stages.map(stage => <section className={styles.column} key={stage.key}><div className={styles.columnHeading}><h3>{stage.label}</h3><span className={styles.count}>{events.filter(item => stage.key === 'unknown' ? !stages.some(candidate => candidate.key !== 'unknown' && candidate.states.includes(item.status)) : stage.states.includes(item.status)).length}</span></div>{events.filter(item => stage.key === 'unknown' ? !stages.some(candidate => candidate.key !== 'unknown' && candidate.states.includes(item.status)) : stage.states.includes(item.status)).map(item => <article className={styles.card} key={item.id}><StatusBadge status={item.status} /><Link href={`/events/${item.id}`}><b>{item.title}</b></Link><p>{item.score == null ? 'Unknown score' : `${Math.round(item.score)} points`} · {item.article_count ?? 0} sources</p><small>{formatDate(item.updated_at, true)}</small></article>)}</section>)}</div>}
  </section>;
}
