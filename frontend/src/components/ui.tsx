'use client';

import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { AlertTriangle, Check, CircleHelp, LoaderCircle, RefreshCcw } from 'lucide-react';
import { cn } from './utils';
import { scoreTone } from '@/lib/format';

export function Button({ className, variant = 'primary', loading, disabled, children, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'secondary' | 'ghost' | 'danger'; loading?: boolean }) {
  return <button {...props} className={cn('button', `button-${variant}`, className)} disabled={loading || disabled} aria-busy={loading || undefined}>{loading && <LoaderCircle size={15} className="spin" aria-hidden="true" />}{children}</button>;
}

export function Panel({ className, children, title, action }: { className?: string; children: ReactNode; title?: string; action?: ReactNode }) {
  return <section className={cn('panel', className)}>{(title || action) && <div className="panel-heading">{title && <h2>{title}</h2>}{action}</div>}{children}</section>;
}

export function StatusBadge({ status }: { status?: string | null }) {
  const labels: Record<string, string> = { new: '新发现', observing: '观察中', claimed: '已认领', researching: '研究中', ready: '待录制', producing: '制作中', published: '已发布', ignored: '已忽略', queued: '排队中', running: '执行中', success: '已完成', succeeded: '已完成', candidate: '候选选题', notified: '已推送', archived: '已归档', blocked: '配置阻塞', retry_wait: '等待重试', failed: '失败' };
  return <span className={cn('status-badge', `status-${status || 'unknown'}`)}><span className="status-dot" />{labels[status || ''] || status || '未知状态'}</span>;
}

export function ScorePill({ value }: { value: number | null | undefined }) {
  const tone = scoreTone(value);
  return <span className={cn('score-pill', `score-${tone}`)}>{value == null ? '未评分' : `${Math.round(value)}`}</span>;
}

export function EmptyState({ title, body, icon = <CircleHelp size={24} /> }: { title: string; body: string; icon?: ReactNode }) {
  return <div className="empty-state"><div className="empty-icon">{icon}</div><h3>{title}</h3><p>{body}</p></div>;
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return <div className="error-state"><AlertTriangle size={20} /><div><strong>暂时无法加载</strong><p>{message}</p>{onRetry && <Button variant="secondary" onClick={onRetry}><RefreshCcw size={14} />重试</Button>}</div></div>;
}

export function LoadingBlock({ label = '正在读取 SignalDesk…' }: { label?: string }) { return <div className="loading-block"><LoaderCircle className="spin" size={20} />{label}</div>; }
export function ConfirmedMark() { return <span className="confirmed-mark" title="已确认"><Check size={13} /></span>; }
