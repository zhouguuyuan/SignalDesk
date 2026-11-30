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
  return <section id="production-content" className={styles.view} role="tabpanel" aria-label="内容生产">
    <h2>{config.contentHeading}</h2><p className="stat-note">显示最近更新的 {events.length} / {eventTotal} 个事件；归档事件请在雷达筛选。</p>
    {!events.length ? <EmptyState icon={<Factory size={24} />} title="还没有制作选题" body="采集并确认一个事件后，在这里跟踪研究、制作、录制与发布。" /> : <div className={styles.board}>{stages.map(stage => <section className={styles.column} key={stage.key}><div className={styles.columnHeading}><h3>{stage.label}</h3><span className={styles.count}>{events.filter(item => stage.key === 'unknown' ? !stages.some(candidate => candidate.key !== 'unknown' && candidate.states.includes(item.status)) : stage.states.includes(item.status)).length}</span></div>{events.filter(item => stage.key === 'unknown' ? !stages.some(candidate => candidate.key !== 'unknown' && candidate.states.includes(item.status)) : stage.states.includes(item.status)).map(item => <article className={styles.card} key={item.id}><StatusBadge status={item.status} /><Link href={`/events/${item.id}`}><b>{item.title}</b></Link><p>{item.score == null ? '分数未知' : `${Math.round(item.score)} 分`} · {item.article_count ?? 0} 条来源</p><small>{formatDate(item.updated_at, true)}</small></article>)}</section>)}</div>}
  </section>;
}
