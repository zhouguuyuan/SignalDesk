'use client';

import Link from 'next/link';
import { Filter, Plus, Search, SlidersHorizontal, Sparkles, ThumbsDown, ThumbsUp } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api, ApiError } from '@/lib/api';
import type { EventItem, Tag } from '@/lib/types';
import { Button, EmptyState, ErrorState, LoadingBlock, Panel, ScorePill, StatusBadge } from '@/components/ui';
import { usePolling } from '@/components/polling';

function feedbackLabel(item: EventItem) {
  if (item.my_feedback === 1) return '已点赞';
  if (item.my_feedback === -1) return '已点踩';
  return '未反馈';
}

const sortLabels: Record<string, string> = {
  interest: '团队兴趣优先（服务端排序）',
  score: '事件分数从高到低',
  updated_at: '最近更新优先',
  first_seen_at: '首次发现优先',
};

export default function RadarPage() {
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
      setError(err instanceof ApiError ? err.message : '读取事件失败。');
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
      // 标签暂不可用时仍显示事件流。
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

  usePolling(load, 30000, true);

  async function vote(item: EventItem, value: 1 | -1) {
    const next = item.my_feedback === value ? 0 : value;
    setBusy(`${item.id}-${value}`);
    try {
      await api.feedback(item.id, next);
      if (!mountedRef.current) return;
      await latestLoad.current();
      await loadTags();
    } catch (err) {
      if (mountedRef.current) setError(err instanceof ApiError ? err.message : '反馈提交失败。');
    } finally {
      if (mountedRef.current) setBusy('');
    }
  }

  const hasFilters = Boolean(query || status || tagId || includeAll || sort !== 'interest');
  const resetFilters = () => {
    setQuery('');
    setDebouncedQuery('');
    setStatus('');
    setTagId('');
    setIncludeAll(false);
    setSort('interest');
  };
  const emptyTitle = hasFilters ? '没有匹配的事件' : '还没有可显示的事件';
  const emptyBody = hasFilters
    ? '试试减少筛选条件，或重置筛选查看全部事件。'
    : '目前没有符合团队兴趣和重大价值门槛的事件。可切换全部历史查看未入选内容。';

  return <div className="page radar-page">
    <header className="page-header">
      <div><p className="eyebrow">工作台 / 趋势雷达</p><h1>趋势雷达</h1><p className="lede">发现值得跟进的事件，把好选题送进生产流程。</p></div>
      <div className="header-actions"><Link href="/settings" className="button button-secondary"><SlidersHorizontal size={15} />来源与标签</Link><Link href="/production" className="button button-primary"><Plus size={15} />生产队列</Link></div>
    </header>
    <div className="filter-bar radar-filter-bar">
      <div className="search-box radar-search"><Search size={15} /><input className="text-input" aria-label="搜索事件" placeholder="搜索事件、实体或关键词" value={query} onChange={event => setQuery(event.target.value)} /></div>
      <select className="select-input" value={includeAll ? 'all' : 'selected'} onChange={event => setIncludeAll(event.target.value === 'all')} aria-label="选题范围"><option value="selected">精选 AI 大事</option><option value="all">全部历史（含未入选）</option></select>
      <select className="select-input" value={status} onChange={event => setStatus(event.target.value)} aria-label="按状态筛选"><option value="">全部状态</option><option value="observing">观察中</option><option value="candidate">候选选题</option><option value="notified">已推送</option><option value="claimed">已认领</option><option value="researching">研究中</option><option value="producing">制作中</option><option value="ready">待录制</option><option value="published">已发布</option><option value="archived">已归档</option></select>
      <details className="radar-secondary-filters"><summary>更多筛选</summary><div className="radar-secondary-controls"><select className="select-input" value={tagId} onChange={event => setTagId(event.target.value)} aria-label="按标签筛选"><option value="">全部标签</option>{tags.filter(tag => !tag.blocked).map(tag => <option key={tag.id} value={tag.id}>{tag.name}</option>)}</select><select className="select-input" value={sort} onChange={event => setSort(event.target.value)} aria-label="排序"><option value="interest">按兴趣</option><option value="score">按分数</option><option value="updated_at">最近更新</option><option value="first_seen_at">首次发现</option></select></div></details>
      {hasFilters && <Button className="radar-reset" variant="ghost" onClick={resetFilters}>重置筛选</Button>}
      <span className="radar-result-count"><Filter size={13} /> {total} 个事件</span>
    </div>
    {error ? <ErrorState message={error} onRetry={load} /> : loading ? <LoadingBlock /> : <div className="radar-layout">
      <Panel title="事件流" action={<span className="radar-sort-description">{sortLabels[sort]} · 30 秒刷新</span>}>
        {events.length === 0 ? <EmptyState icon={<Sparkles size={24} />} title={emptyTitle} body={emptyBody} /> : <div className="radar-table-wrap"><table className="radar-table"><thead><tr><th>事件</th><th>兴趣</th><th>分数</th><th>状态</th><th>反馈</th><th aria-label="操作" /></tr></thead><tbody>{events.map((item) => <tr key={item.id}><td><Link href={`/events/${item.id}`} className="event-title">{item.title}</Link><div className="event-meta">{item.event_type || '事件'} · {item.article_count ?? 0} 条来源 {item.entities?.length ? `· ${item.entities.slice(0, 2).join('、')}` : ''}</div><div className="event-tags">{item.tags?.length ? item.tags.map(tag => <span className="tag-chip" key={tag.id}>{tag.name}</span>) : <span className="tag-unknown">待补标签</span>}</div>{item.interest_reason && <div className="event-meta">{item.exploring ? '探索展示' : item.interest_allowed ? '兴趣允许' : '兴趣较低'} · {item.interest_reason}</div>}{item.selection?.reason && <div className="event-meta">{item.selection.eligible ? '入选' : '未入选'} · {item.selection.reason}</div>}</td><td><span className="provider-state" title="团队兴趣权重，中立值为 1">{item.interest_score == null ? '待分类' : `×${item.interest_score.toFixed(2)}`}</span><div className="event-meta">{item.interest_allowed === false ? '低于门槛' : item.exploring ? '探索中' : '团队偏好'}</div></td><td><ScorePill value={item.score} /></td><td><StatusBadge status={item.status} /></td><td><div className="feedback-actions"><button className={`feedback-button ${item.my_feedback === 1 ? 'active' : ''}`} aria-label={`${item.title} ${item.my_feedback === 1 ? '撤销点赞' : '点赞'}`} title={feedbackLabel(item)} disabled={role === 'viewer' || busy === `${item.id}-1`} onClick={() => vote(item, 1)}><ThumbsUp size={14} /><span>{item.feedback?.likes || 0}</span></button><button className={`feedback-button ${item.my_feedback === -1 ? 'negative' : ''}`} aria-label={`${item.title} ${item.my_feedback === -1 ? '撤销点踩' : '点踩'}`} title={feedbackLabel(item)} disabled={role === 'viewer' || busy === `${item.id}--1`} onClick={() => vote(item, -1)}><ThumbsDown size={14} /><span>{item.feedback?.dislikes || 0}</span></button></div></td><td><Link href={`/events/${item.id}`} className="button button-ghost">查看</Link></td></tr>)}</tbody></table></div>}
      </Panel>
    </div>}
  </div>;
}
