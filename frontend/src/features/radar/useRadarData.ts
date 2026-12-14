'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { api, ApiError } from '@/lib/api';
import type { EventItem, Tag } from '@/lib/types';

export function useRadarData() {
  const [events, setEvents] = useState<EventItem[]>([]);
  const [total, setTotal] = useState(0);
  const [includeAll, setIncludeAll] = useState(false);
  const [status, setStatus] = useState('');
  const [sort, setSort] = useState('interest');
  const [tagId, setTagId] = useState('');
  const [query, setQuery] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [tags, setTags] = useState<Tag[]>([]);
  const [role, setRole] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState('');
  const mountedRef = useRef(false);
  const requestVersionRef = useRef(0);

  const load = useCallback(async () => {
    const requestVersion = ++requestVersionRef.current;
    try {
      const data = await api.events(new URLSearchParams({
        ...(status ? { status } : {}),
        ...(debouncedQuery ? { q: debouncedQuery } : {}),
        ...(tagId ? { tag_id: tagId } : {}),
        ...(includeAll ? { include_all: 'true' } : {}),
        sort,
      }).toString());
      if (!mountedRef.current || requestVersion !== requestVersionRef.current) return;
      setEvents(data.items || []);
      setTotal(data.total || 0);
      setError('');
    } catch (err) {
      if (!mountedRef.current || requestVersion !== requestVersionRef.current) return;
      setError(err instanceof ApiError ? err.message : 'Could not load events.');
    } finally {
      if (mountedRef.current && requestVersion === requestVersionRef.current) setLoading(false);
    }
  }, [debouncedQuery, includeAll, sort, status, tagId]);
  const latestLoad = useRef(load);
  useEffect(() => { latestLoad.current = load; }, [load]);

  const loadTags = useCallback(async () => {
    try {
      const data = await api.tags();
      if (mountedRef.current) setTags(data.items || []);
    } catch {
      // Keep the event feed visible when tags are temporarily unavailable.
    }
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      requestVersionRef.current += 1;
    };
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedQuery(query.trim()), 300);
    return () => window.clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    setLoading(true);
    void load();
  }, [load]);

  useEffect(() => {
    void loadTags();
    api.me().then(user => {
      if (mountedRef.current) setRole(user.role);
    }).catch(() => undefined);
  }, [loadTags]);

  async function vote(item: EventItem, value: 1 | -1) {
    const next = item.my_feedback === value ? 0 : value;
    setBusy(`${item.id}-${value}`);
    try {
      await api.feedback(item.id, next);
      if (!mountedRef.current) return;
      await latestLoad.current();
      await loadTags();
    } catch (err) {
      if (mountedRef.current) setError(err instanceof ApiError ? err.message : 'Could not submit feedback.');
    } finally {
      if (mountedRef.current) setBusy('');
    }
  }

  function resetFilters() {
    setQuery('');
    setDebouncedQuery('');
    setStatus('');
    setTagId('');
    setIncludeAll(false);
    setSort('interest');
  }

  const hasFilters = Boolean(query || status || tagId || includeAll || sort !== 'interest');
  return { events, total, includeAll, setIncludeAll, status, setStatus, sort, setSort, tagId, setTagId, query, setQuery, tags, role, loading, error, busy, load, vote, resetFilters, hasFilters };
}
