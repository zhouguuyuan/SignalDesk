'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { api, ApiError } from '@/lib/api';
import type { EventItem, Job } from '@/lib/types';

export function useProductionData() {
  const [view, setView] = useState<'content' | 'tasks'>('content');
  const [jobs, setJobs] = useState<Job[]>([]);
  const [events, setEvents] = useState<EventItem[]>([]);
  const [eventTotal, setEventTotal] = useState(0);
  const [jobTotal, setJobTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [retrying, setRetrying] = useState('');
  const mountedRef = useRef(false);
  const requestVersionRef = useRef(0);

  const load = useCallback(async () => {
    const requestVersion = ++requestVersionRef.current;
    try {
      const [tasks, eventData] = await Promise.all([api.jobs(), api.events('sort=updated_at&limit=100')]);
      if (!mountedRef.current || requestVersion !== requestVersionRef.current) return;
      setJobs(tasks.items || []);
      setJobTotal(tasks.total ?? tasks.items.length);
      setEvents(eventData.items || []);
      setEventTotal(eventData.total);
      setError('');
    } catch (err) {
      if (mountedRef.current && requestVersion === requestVersionRef.current) setError(err instanceof ApiError ? err.message : 'Could not load production status.');
    } finally {
      if (mountedRef.current && requestVersion === requestVersionRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    void load();
    return () => {
      mountedRef.current = false;
      requestVersionRef.current += 1;
    };
  }, [load]);

  async function retry(id: string) {
    setRetrying(id);
    try {
      await api.retryJob(id);
      await load();
    } catch (err) {
      if (mountedRef.current) setError(err instanceof ApiError ? err.message : 'Could not retry.');
    } finally {
      if (mountedRef.current) setRetrying('');
    }
  }

  return { view, setView, jobs, events, eventTotal, jobTotal, loading, error, retrying, load, retry };
}
