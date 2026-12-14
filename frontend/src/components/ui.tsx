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
  const labels: Record<string, string> = { new: 'New', observing: 'Observing', claimed: 'Claimed', researching: 'Researching', ready: 'Ready to record', producing: 'Producing', published: 'Published', ignored: 'Ignored', queued: 'Queued', running: 'Running', success: 'Completed', succeeded: 'Completed', candidate: 'Candidate', notified: 'Notified', archived: 'Archived', blocked: 'Configuration required', retry_wait: 'Waiting to retry', failed: 'Failed' };
  return <span className={cn('status-badge', `status-${status || 'unknown'}`)}><span className="status-dot" />{labels[status || ''] || status || 'Unknown state'}</span>;
}

export function ScorePill({ value }: { value: number | null | undefined }) {
  const tone = scoreTone(value);
  return <span className={cn('score-pill', `score-${tone}`)}>{value == null ? 'Not scored' : `${Math.round(value)}`}</span>;
}

export function EmptyState({ title, body, icon = <CircleHelp size={24} /> }: { title: string; body: string; icon?: ReactNode }) {
  return <div className="empty-state"><div className="empty-icon">{icon}</div><h3>{title}</h3><p>{body}</p></div>;
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return <div className="error-state"><AlertTriangle size={20} /><div><strong>Unable to load right now</strong><p>{message}</p>{onRetry && <Button variant="secondary" onClick={onRetry}><RefreshCcw size={14} />Retry</Button>}</div></div>;
}

export function LoadingBlock({ label = 'Loading SignalDesk…' }: { label?: string }) { return <div className="loading-block"><LoaderCircle className="spin" size={20} />{label}</div>; }
export function ConfirmedMark() { return <span className="confirmed-mark" title="Confirmed"><Check size={13} /></span>; }
