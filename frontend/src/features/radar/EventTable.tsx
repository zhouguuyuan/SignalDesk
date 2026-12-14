'use client';

import Link from 'next/link';
import { ThumbsDown, ThumbsUp } from 'lucide-react';
import type { EventItem } from '@/lib/types';
import { ScorePill, StatusBadge } from '@/components/ui';
import type { RadarConfig, RadarColumn } from './config';
import { getRadarColumns } from './config';
import styles from './feature.module.css';

function feedbackLabel(item: EventItem) {
  if (item.my_feedback === 1) return 'Upvoted';
  if (item.my_feedback === -1) return 'Downvoted';
  return 'No feedback';
}

const columnLabels: Record<RadarColumn, string> = { interest: 'Interest', score: 'Score', status: 'Status', feedback: 'Feedback' };

type EventTableProps = {
  events: EventItem[];
  config: RadarConfig;
  role: string;
  busy: string;
  onVote: (item: EventItem, value: 1 | -1) => void;
};

export function EventTable({ events, config, role, busy, onVote }: EventTableProps) {
  const columns = getRadarColumns(config);
  return <div className={styles.tableWrap}><table className={styles.table}><thead><tr><th className={styles.headerEvent}>Event</th>{columns.map(column => <th className={styles.headerCell} key={column}>{columnLabels[column]}</th>)}<th className={styles.headerActions} aria-label="Actions" /></tr></thead><tbody>{events.map(item => <tr key={item.id}>
    <td className={styles.cellEvent}><Link href={`/events/${item.id}`} className={styles.eventTitle}>{item.title}</Link><div className={styles.eventMeta}>{item.event_type || 'Event'} · {item.article_count ?? 0} sources {item.entities?.length ? `· ${item.entities.slice(0, 2).join(', ')}` : ''}</div>{config.showTags && <div className={styles.eventTags}>{item.tags?.length ? item.tags.map(tag => <span className={styles.tagChip} key={tag.id}>{tag.name}</span>) : <span className={styles.tagUnknown}>Needs tags</span>}</div>}{item.interest_reason && <div className={styles.eventMeta}>{item.exploring ? 'Exploration sample' : item.interest_allowed ? 'Interest allowed' : 'Low interest'} · {item.interest_reason}</div>}{config.showSelectionReason && item.selection?.reason && <div className={styles.eventMeta}>{item.selection.eligible ? 'Selected' : 'Not selected'} · {item.selection.reason}</div>}</td>
    {columns.map(column => {
      if (column === 'interest') return <td className={styles.cellInterest} key={column}><span className="provider-state" title="Team interest weight; neutral is 1">{item.interest_score == null ? 'Unclassified' : `×${item.interest_score.toFixed(2)}`}</span><div className={styles.eventMeta}>{item.interest_allowed === false ? 'Below threshold' : item.exploring ? 'Exploring' : 'Team preference'}</div></td>;
      if (column === 'score') return <td className={styles.cellScore} key={column}><ScorePill value={item.score} /></td>;
      if (column === 'status') return <td className={styles.cellStatus} key={column}><StatusBadge status={item.status} /></td>;
      return <td className={styles.cellFeedback} key={column}><div className={styles.feedbackActions}><button className={`${styles.feedbackButton} ${item.my_feedback === 1 ? styles.feedbackActive : ''}`} aria-label={`${item.title} ${item.my_feedback === 1 ? 'Remove upvote' : 'Upvote'}`} title={feedbackLabel(item)} disabled={role === 'viewer' || busy === `${item.id}-1`} onClick={() => onVote(item, 1)}><ThumbsUp size={14} /><span>{item.feedback?.likes || 0}</span></button><button className={`${styles.feedbackButton} ${item.my_feedback === -1 ? styles.feedbackNegative : ''}`} aria-label={`${item.title} ${item.my_feedback === -1 ? 'Remove downvote' : 'Downvote'}`} title={feedbackLabel(item)} disabled={role === 'viewer' || busy === `${item.id}--1`} onClick={() => onVote(item, -1)}><ThumbsDown size={14} /><span>{item.feedback?.dislikes || 0}</span></button></div></td>;
    })}
    <td className={styles.cellActions}><Link href={`/events/${item.id}`} className="button button-ghost">View</Link></td>
  </tr>)}</tbody></table></div>;
}
