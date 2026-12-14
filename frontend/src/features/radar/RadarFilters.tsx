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
    <div className={`search-box ${styles.search}`}><Search size={15} /><input className="text-input" aria-label="Search events" placeholder="Search events, entities, or keywords" value={query} onChange={event => setQuery(event.target.value)} /></div>
    <select className="select-input" value={includeAll ? 'all' : 'selected'} onChange={event => setIncludeAll(event.target.value === 'all')} aria-label="Story scope"><option value="selected">Selected major AI events</option><option value="all">All history (including unselected)</option></select>
    <select className="select-input" value={status} onChange={event => setStatus(event.target.value)} aria-label="Filter by status"><option value="">All statuses</option><option value="observing">Observing</option><option value="candidate">Candidate</option><option value="notified">Notified</option><option value="claimed">Claimed</option><option value="researching">Researching</option><option value="producing">Producing</option><option value="ready">Ready to record</option><option value="published">Published</option><option value="archived">Archived</option></select>
    <details className={styles.secondaryFilters}><summary>More filters</summary><div className={styles.secondaryControls}><select className="select-input" value={tagId} onChange={event => setTagId(event.target.value)} aria-label="Filter by tag"><option value="">All tags</option>{tags.filter(tag => !tag.blocked).map(tag => <option key={tag.id} value={tag.id}>{tag.name}</option>)}</select><select className="select-input" value={sort} onChange={event => setSort(event.target.value)} aria-label="Sort"><option value="interest">By interest</option><option value="score">By score</option><option value="updated_at">Recently updated</option><option value="first_seen_at">First seen</option></select></div></details>
    {hasFilters && <Button className={styles.reset} variant="ghost" onClick={resetFilters}>Reset filters</Button>}
    <span className={styles.resultCount}><Filter size={13} /> {total} events</span>
  </div>;
}
