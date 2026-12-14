'use client';

import { useCallback, useEffect, useState } from 'react';
import { useParams } from 'next/navigation';
import { api, ApiError } from '@/lib/api';
import type { EventDetail, Tag } from '@/lib/types';
import { usePolling } from '@/components/polling';

export function useEventDetail() {
  const { id } = useParams<{ id: string }>();
  const [data, setData] = useState<EventDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState('');
  const [role, setRole] = useState('');
  const [tagCatalog, setTagCatalog] = useState<Tag[]>([]);
  const [selectedTagIds, setSelectedTagIds] = useState<string[]>([]);

  const load = useCallback(async () => {
    try {
      const eventData = await api.event(id);
      setData(eventData);
      setSelectedTagIds((eventData.event.tags || []).filter(tag => tag.slug !== 'unknown').map(tag => tag.id));
      setError('');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not load event details.');
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    load();
    api.tags().then(result => setTagCatalog(result.items || [])).catch(() => undefined);
    api.me().then(user => setRole(user.role)).catch(() => undefined);
  }, [load]);
  usePolling(load, 30000, true);

  async function action(name: string, fn: () => Promise<unknown>) {
    setBusy(name);
    try { await fn(); await load(); }
    catch (err) { setError(err instanceof ApiError ? err.message : 'Could not complete the action.'); }
    finally { setBusy(''); }
  }

  return { id, data, loading, error, busy, role, tagCatalog, selectedTagIds, setSelectedTagIds, load, action };
}
