'use client';

import { api } from '@/lib/api';
import { ErrorState, LoadingBlock } from '@/components/ui';
import { eventDetailConfig } from './config';
import { EventEvidence } from './EventEvidence';
import { EventHeader } from './EventHeader';
import { EventSidebar } from './EventSidebar';
import { useEventDetail } from './useEventDetail';
import styles from './feature.module.css';

export default function EventDetailPage() {
  const state = useEventDetail();
  const { data, loading, error, busy, role, tagCatalog, selectedTagIds, setSelectedTagIds, load, action } = state;

  async function handleAction(name: string, jobId?: string) {
    const event = data!.event;
    if (name === 'claim') return action(name, () => api.claim(event.id));
    if (name === 'observe' || name === 'ignore') return action(name, () => api.decision(event.id, name));
    if (name === 'feedback-up' || name === 'feedback-down') {
      const value = name === 'feedback-up' ? (event.my_feedback === 1 ? 0 : 1) : (event.my_feedback === -1 ? 0 : -1);
      return action(name, () => api.feedback(event.id, value));
    }
    if (name === 'tags') return action(name, () => api.updateEventTags(event.id, selectedTagIds));
    if (name === 'research') return action(name, () => api.research(event.id));
    if (jobId) return action(name, () => api.retryJob(jobId));
  }

  if (loading) return <div className="page"><LoadingBlock /></div>;
  if (error && !data) return <div className="page"><ErrorState message={error} onRetry={load} /></div>;
  if (!data) return null;
  return <div className={`page ${styles.root}`}>
    <EventHeader event={data.event} busy={busy} titleSuffix={eventDetailConfig.titleSuffix} onAction={name => void handleAction(name)} />
    {error && <div style={{ marginBottom: 16 }}><ErrorState message={error} /></div>}
    <div className={styles.detailGrid}><EventEvidence data={data} role={role} busy={busy} tagCatalog={tagCatalog} selectedTagIds={selectedTagIds} setSelectedTagIds={setSelectedTagIds} onAction={name => void handleAction(name)} onRefresh={load} showInterestSummary={eventDetailConfig.showInterestSummary} /><EventSidebar data={data} onAction={(name, jobId) => void handleAction(name, jobId)} showScoreHistory={eventDetailConfig.showScoreHistory} /></div>
  </div>;
}

export { eventDetailConfig };
