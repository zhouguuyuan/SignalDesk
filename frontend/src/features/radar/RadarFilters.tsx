'use client';

import { Filter, Search } from 'lucide-react';
import { Button } from '@/components/ui';
import type { Tag } from '@/lib/types';
import styles from './feature.module.css';

type RadarFiltersProps = {
  query: string;
  setQuery: (value: string) => void;
  includeAll: boolean;
  setIncludeAll: (value: boolean) => void;
  status: string;
  setStatus: (value: string) => void;
  tagId: string;
  setTagId: (value: string) => void;
  sort: string;
  setSort: (value: string) => void;
  tags: Tag[];
  hasFilters: boolean;
  resetFilters: () => void;
  total: number;
};

export function RadarFilters({ query, setQuery, includeAll, setIncludeAll, status, setStatus, tagId, setTagId, sort, setSort, tags, hasFilters, resetFilters, total }: RadarFiltersProps) {
  return <div className={`filter-bar ${styles.filterBar}`}>
    <div className={`search-box ${styles.search}`}><Search size={15} /><input className="text-input" aria-label="搜索事件" placeholder="搜索事件、实体或关键词" value={query} onChange={event => setQuery(event.target.value)} /></div>
    <select className="select-input" value={includeAll ? 'all' : 'selected'} onChange={event => setIncludeAll(event.target.value === 'all')} aria-label="选题范围"><option value="selected">精选 AI 大事</option><option value="all">全部历史（含未入选）</option></select>
    <select className="select-input" value={status} onChange={event => setStatus(event.target.value)} aria-label="按状态筛选"><option value="">全部状态</option><option value="observing">观察中</option><option value="candidate">候选选题</option><option value="notified">已推送</option><option value="claimed">已认领</option><option value="researching">研究中</option><option value="producing">制作中</option><option value="ready">待录制</option><option value="published">已发布</option><option value="archived">已归档</option></select>
    <details className={styles.secondaryFilters}><summary>更多筛选</summary><div className={styles.secondaryControls}><select className="select-input" value={tagId} onChange={event => setTagId(event.target.value)} aria-label="按标签筛选"><option value="">全部标签</option>{tags.filter(tag => !tag.blocked).map(tag => <option key={tag.id} value={tag.id}>{tag.name}</option>)}</select><select className="select-input" value={sort} onChange={event => setSort(event.target.value)} aria-label="排序"><option value="interest">按兴趣</option><option value="score">按分数</option><option value="updated_at">最近更新</option><option value="first_seen_at">首次发现</option></select></div></details>
    {hasFilters && <Button className={styles.reset} variant="ghost" onClick={resetFilters}>重置筛选</Button>}
    <span className={styles.resultCount}><Filter size={13} /> {total} 个事件</span>
  </div>;
}
