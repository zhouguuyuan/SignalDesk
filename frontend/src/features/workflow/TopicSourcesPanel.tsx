import Link from 'next/link';
import { ExternalLink } from 'lucide-react';
import { Button, Panel } from '@/components/ui';
import type { SelectionStrategy } from '@/lib/types';
import type { WorkflowEditor } from './use-workflow';
import styles from './feature.module.css';

export function TopicSourcesPanel({ editor }: { editor: WorkflowEditor }) {
  const { config, catalog, sources, topicDrafts, sourceDraft, sourceBusy, editable, isAdmin,
    updateTopic, applyTopicPreset, commitTopicTerms, setSourceDraft, createCustomSource } = editor;
  const topic = config.topic;
  const strategy = catalog.strategies.find(item => item.id === topic.selection_strategy);
  const creatable = catalog.adapters.filter(item => item.can_create);
  function capability(kind: string) {
    return catalog.adapters.find(item => item.kind === kind || item.aliases.includes(kind));
  }
  return <Panel title="Topics and sources">
    <div className={styles['workflow-link-row']}><span className="stat-note">Topics define what to collect; source adapters define how to collect it.</span><Link className="button button-ghost" href="/settings"><ExternalLink size={14} />Manage sources</Link></div>
    <label className="form-label">Apply a topic preset<select className={['select-input', styles['workflow-full-input']].join(' ')} value="" onChange={event => applyTopicPreset(event.target.value)} disabled={!editable}><option value="">Choose a preset, then customize its copy</option>{catalog.topic_presets.map(preset => <option key={preset.id} value={preset.id}>{preset.name}</option>)}</select></label>
    <p className="stat-note">Presets replace only the current topic draft. They do not change models or budget grants, create sources, or trigger collection.</p>
    <div className={styles['topic-fields']}>
      <label className="form-label">Topic ID<input className="text-input" value={topic.id} onChange={event => updateTopic({ id: event.target.value })} disabled={!editable} /></label>
      <label className="form-label">Topic name<input id="topic-name" className="text-input" value={topic.name} onChange={event => updateTopic({ name: event.target.value })} disabled={!editable} /></label>
      <label className="form-label">Selection strategy<select className="select-input" value={topic.selection_strategy} onChange={event => updateTopic({ selection_strategy: event.target.value as SelectionStrategy, categories: [] })} disabled={!editable}>{catalog.strategies.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <label className="form-label">Minimum importance (not used by keyword selection)<small className={styles['field-hint']}>Unknown importance stays unknown and grants no scoring or notification permission.</small><input className="text-input" type="number" min="0" max="100" step="1" value={topic.minimum_importance} onChange={event => updateTopic({ minimum_importance: Number(event.target.value) })} disabled={!editable} /></label>
      {(['include', 'exclude', 'tags'] as const).map(name => <label className="form-label" key={name}>{name === 'include' ? 'Include terms (comma-separated)' : name === 'exclude' ? 'Exclude terms (comma-separated)' : 'Tags (comma-separated)'}<input className="text-input" value={topicDrafts[name]} onChange={event => commitTopicTerms(name, event.target.value)} disabled={!editable} /></label>)}
    </div>
    <p className="stat-note">{strategy?.description}</p>
    <fieldset className={styles['source-check-list']}><legend className="form-label">Selected categories</legend>
      <label className={styles['source-check']}><input type="checkbox" checked={topic.categories.length === 0} disabled={!editable} onChange={event => updateTopic({ categories: event.target.checked ? [] : strategy?.categories.map(item => item.id) ?? [] })} />All supported categories (no additional filter)</label>
      {strategy?.categories.map(category => <label className={styles['source-check']} key={category.id}><input type="checkbox" checked={topic.categories.includes(category.id)} disabled={!editable} onChange={event => updateTopic({ categories: event.target.checked ? [...topic.categories, category.id] : topic.categories.filter(id => id !== category.id) })} />{category.name}</label>)}
    </fieldset>
    <div className="form-group"><label className="form-label" htmlFor="topic-query">Search query</label><textarea id="topic-query" className={['textarea', styles['compact-textarea']].join(' ')} value={topic.query} onChange={event => updateTopic({ query: event.target.value })} disabled={!editable} /><p className="stat-note">Queries go only to adapters that support them. Fixed subscriptions still collect normally and are filtered locally by topic.</p></div>
    <fieldset className={styles['source-check-list']}><legend className="form-label">Source scope</legend>
      <label className={styles['source-check']}><input type="checkbox" checked={topic.source_ids === null} disabled={!editable} onChange={event => updateTopic({ source_ids: event.target.checked ? null : [] })} />All sources, including future additions</label>
      {sources.length ? sources.map(source => <label className={styles['source-check']} key={source.id}><input type="checkbox" checked={topic.source_ids === null || topic.source_ids.includes(source.id)} disabled={!editable} onChange={event => {
        const ids = topic.source_ids === null ? sources.map(item => item.id).filter(id => id !== source.id) : event.target.checked ? [...topic.source_ids, source.id] : topic.source_ids.filter(id => id !== source.id);
        updateTopic({ source_ids: ids });
      }} />{source.name}<small>{capability(source.kind)?.supports_query ? 'Source-side queries supported' : 'Fixed source · local filtering'}</small></label>) : <span className="stat-note">No sources available. Configure sources in Settings first.</span>}
    </fieldset>
    <form className={styles['source-create-form']} onSubmit={createCustomSource}>
      <div className={styles['source-create-heading']}><strong>Add a public source</strong><span className="provider-state">Administrators only · server validates public addresses</span></div>
      <div className={styles['source-create-grid']}>
        <label className="form-label">Name<input className="text-input" required value={sourceDraft.name} onChange={event => setSourceDraft({ ...sourceDraft, name: event.target.value })} disabled={!editable} placeholder="e.g. Team RSS" /></label>
        <label className="form-label">URL<input className="text-input" required type="url" value={sourceDraft.url} onChange={event => setSourceDraft({ ...sourceDraft, url: event.target.value })} disabled={!editable} placeholder="https://example.com/feed.xml" /></label>
        <label className="form-label">Type<select className="select-input" value={sourceDraft.kind} onChange={event => setSourceDraft({ ...sourceDraft, kind: event.target.value as typeof sourceDraft.kind })} disabled={!editable}>{creatable.map(adapter => <option key={adapter.kind} value={adapter.kind}>{adapter.name}</option>)}</select></label>
        <label className="form-label">Interval (seconds)<input className="text-input" required type="number" min="60" max="86400" value={sourceDraft.interval_seconds} onChange={event => setSourceDraft({ ...sourceDraft, interval_seconds: Number(event.target.value) })} disabled={!editable} /></label>
      </div>
      <label className={styles['source-check']}><input type="checkbox" checked={sourceDraft.allow_http} onChange={event => setSourceDraft({ ...sourceDraft, allow_http: event.target.checked })} disabled={!editable} />Allow HTTP (off by default)</label>
      {isAdmin && <Button type="submit" loading={sourceBusy} disabled={!editable || !creatable.length}>Add source</Button>}
    </form>
  </Panel>;
}
