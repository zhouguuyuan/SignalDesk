'use client';

import Link from 'next/link';
import { ThumbsDown, ThumbsUp } from 'lucide-react';
import type { EventItem } from '@/lib/types';
import { ScorePill, StatusBadge } from '@/components/ui';
import type { RadarConfig, RadarColumn } from './config';
import { getRadarColumns } from './config';
import styles from './feature.module.css';

function feedbackLabel(item: EventItem) {
  if (item.my_feedback === 1) return '已点赞';
  if (item.my_feedback === -1) return '已点踩';
  return '未反馈';
}

const columnLabels: Record<RadarColumn, string> = { interest: '兴趣', score: '分数', status: '状态', feedback: '反馈' };

type EventTableProps = {
  events: EventItem[];
  config: RadarConfig;
  role: string;
  busy: string;
  onVote: (item: EventItem, value: 1 | -1) => void;
};

export function EventTable({ events, config, role, busy, onVote }: EventTableProps) {
  const columns = getRadarColumns(config);
  return <div className={styles.tableWrap}><table className={styles.table}><thead><tr><th className={styles.headerEvent}>事件</th>{columns.map(column => <th className={styles.headerCell} key={column}>{columnLabels[column]}</th>)}<th className={styles.headerActions} aria-label="操作" /></tr></thead><tbody>{events.map(item => <tr key={item.id}>
    <td className={styles.cellEvent}><Link href={`/events/${item.id}`} className={styles.eventTitle}>{item.title}</Link><div className={styles.eventMeta}>{item.event_type || '事件'} · {item.article_count ?? 0} 条来源 {item.entities?.length ? `· ${item.entities.slice(0, 2).join('、')}` : ''}</div>{config.showTags && <div className={styles.eventTags}>{item.tags?.length ? item.tags.map(tag => <span className={styles.tagChip} key={tag.id}>{tag.name}</span>) : <span className={styles.tagUnknown}>待补标签</span>}</div>}{item.interest_reason && <div className={styles.eventMeta}>{item.exploring ? '探索展示' : item.interest_allowed ? '兴趣允许' : '兴趣较低'} · {item.interest_reason}</div>}{config.showSelectionReason && item.selection?.reason && <div className={styles.eventMeta}>{item.selection.eligible ? '入选' : '未入选'} · {item.selection.reason}</div>}</td>
    {columns.map(column => {
      if (column === 'interest') return <td className={styles.cellInterest} key={column}><span className="provider-state" title="团队兴趣权重，中立值为 1">{item.interest_score == null ? '待分类' : `×${item.interest_score.toFixed(2)}`}</span><div className={styles.eventMeta}>{item.interest_allowed === false ? '低于门槛' : item.exploring ? '探索中' : '团队偏好'}</div></td>;
      if (column === 'score') return <td className={styles.cellScore} key={column}><ScorePill value={item.score} /></td>;
      if (column === 'status') return <td className={styles.cellStatus} key={column}><StatusBadge status={item.status} /></td>;
      return <td className={styles.cellFeedback} key={column}><div className={styles.feedbackActions}><button className={`${styles.feedbackButton} ${item.my_feedback === 1 ? styles.feedbackActive : ''}`} aria-label={`${item.title} ${item.my_feedback === 1 ? '撤销点赞' : '点赞'}`} title={feedbackLabel(item)} disabled={role === 'viewer' || busy === `${item.id}-1`} onClick={() => onVote(item, 1)}><ThumbsUp size={14} /><span>{item.feedback?.likes || 0}</span></button><button className={`${styles.feedbackButton} ${item.my_feedback === -1 ? styles.feedbackNegative : ''}`} aria-label={`${item.title} ${item.my_feedback === -1 ? '撤销点踩' : '点踩'}`} title={feedbackLabel(item)} disabled={role === 'viewer' || busy === `${item.id}--1`} onClick={() => onVote(item, -1)}><ThumbsDown size={14} /><span>{item.feedback?.dislikes || 0}</span></button></div></td>;
    })}
    <td className={styles.cellActions}><Link href={`/events/${item.id}`} className="button button-ghost">查看</Link></td>
  </tr>)}</tbody></table></div>;
}
