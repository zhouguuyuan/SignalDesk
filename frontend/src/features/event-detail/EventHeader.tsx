import Link from 'next/link';
import { ArrowLeft, ThumbsDown, ThumbsUp } from 'lucide-react';
import type { EventItem } from '@/lib/types';
import { formatDate } from '@/lib/format';
import { Button, ScorePill, StatusBadge } from '@/components/ui';
import styles from './feature.module.css';

export function EventHeader({ event, busy, titleSuffix, onAction }: { event: EventItem; busy: string; titleSuffix: string; onAction: (name: string) => void }) {
  return <>
    <div style={{ marginBottom: 20 }}><Link href="/radar" className="button button-ghost"><ArrowLeft size={15} />回到雷达</Link></div>
    <header className="page-header">
      <div className={styles.detailTitle}><div><p className="eyebrow">{titleSuffix} / {event.event_type || 'breaking_news'}</p><h1>{event.title}</h1><div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}><StatusBadge status={event.status} /><span style={{ color: 'var(--muted)', fontSize: 11 }}>首次发现 {formatDate(event.first_seen_at)}</span><span style={{ color: 'var(--muted)', fontSize: 11 }}>修订 {event.revision ?? '—'}</span></div></div></div>
      <div className="header-actions"><ScorePill value={event.score} /><Button variant="secondary" loading={busy === 'claim'} disabled={event.can_claim === false || !!event.owner_id} onClick={() => onAction('claim')}>{event.owner_id ? `已由 ${event.owner_name || '团队成员'} 认领` : '确认制作并认领'}</Button><Button variant="secondary" loading={busy === 'observe'} onClick={() => onAction('observe')}>观察</Button><Button variant="danger" loading={busy === 'ignore'} onClick={() => onAction('ignore')}>忽略</Button></div>
    </header>
    {!event.owner_id && <p className="stat-note">查看通知不会开工。团队成员确认制作并认领后，才自动启动研究、PPT 和口播任务。</p>}
  </>;
}

export function FeedbackButtons({ event, role, busy, onAction }: { event: EventItem; role: string; busy: string; onAction: (name: string) => void }) {
  return <div className={`${styles.feedbackActions} ${styles.feedbackActionsLarge}`}><button className={`${styles.feedbackButton} ${event.my_feedback === 1 ? styles.feedbackActive : ''}`} aria-label={event.my_feedback === 1 ? '撤销点赞' : '点赞'} disabled={role === 'viewer'} onClick={() => onAction('feedback-up')}><ThumbsUp size={16} />点赞 <span>{event.feedback?.likes || 0}</span></button><button className={`${styles.feedbackButton} ${event.my_feedback === -1 ? styles.feedbackNegative : ''}`} aria-label={event.my_feedback === -1 ? '撤销点踩' : '点踩'} disabled={role === 'viewer'} onClick={() => onAction('feedback-down')}><ThumbsDown size={16} />点踩 <span>{event.feedback?.dislikes || 0}</span></button></div>;
}
