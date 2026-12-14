'use client';

import Link from 'next/link';
import { Database, Gauge, KeyRound, Plus, RefreshCcw, Save, Settings2, Tags as TagsIcon } from 'lucide-react';
import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { api, ApiError } from '@/lib/api';
import type { Settings, Source, Tag, TagPreference } from '@/lib/types';
import { Button, EmptyState, ErrorState, LoadingBlock, Panel } from '@/components/ui';
import { settingsConfig } from './config';
import styles from './feature.module.css';
import { Deployment } from './deployment';

type TagDraft = { slug: string; name: string; description: string; aliases: string; base_weight: string; blocked: boolean };
const emptyTag: TagDraft = { slug: '', name: '', description: '', aliases: '', base_weight: '1', blocked: false };

function draftFor(tag: Tag): TagDraft {
  return { slug: tag.slug, name: tag.name, description: tag.description || '', aliases: tag.aliases.join(', '), base_weight: String(tag.base_weight), blocked: tag.blocked };
}

export default function SettingsPage() {
  const [tab, setTab] = useState<'sources' | 'providers' | 'scoring' | 'tags' | 'deployment'>('sources');
  const [sources, setSources] = useState<Source[]>([]);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [tags, setTags] = useState<Tag[]>([]);
  const [preferences, setPreferences] = useState<TagPreference>({ enabled: true, threshold: 0.85, exploration_rate: 0.1 });
  const [newTag, setNewTag] = useState<TagDraft>(emptyTag);
  const [editing, setEditing] = useState<Record<string, TagDraft>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState('');
  const [notice, setNotice] = useState('');
  const isAdmin = settings?.role === 'admin';

  const load = useCallback(async () => {
    try {
      const [sourceData, settingData, tagData] = await Promise.all([api.sources(), api.settings(), api.tags()]);
      setSources(sourceData.items || []);
      setSettings(settingData);
      setTags(tagData.items || []);
      setPreferences(tagData.preferences || settingData.scoring_config?.preferences || { enabled: true, threshold: 0.85, exploration_rate: 0.1 });
      setError('');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not load settings.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  async function toggle(source: Source) {
    setBusy(source.id);
    try { await api.updateSource(source.id, { enabled: !source.enabled }); await load(); }
    catch (err) { setNotice(err instanceof ApiError ? err.message : 'Could not update the source.'); }
    finally { setBusy(''); }
  }

  async function collect(source: Source) {
    setBusy(`collect-${source.id}`);
    try { await api.collectSource(source.id); setNotice(`Collection requested for ${source.name}.`); }
    catch (err) { setNotice(err instanceof ApiError ? err.message : 'Could not submit the collection request.'); }
    finally { setBusy(''); }
  }

  function toPayload(draft: TagDraft) {
    return { slug: draft.slug.trim(), name: draft.name.trim(), description: draft.description.trim(), aliases: draft.aliases.split(',').map(value => value.trim()).filter(Boolean), base_weight: Number(draft.base_weight), blocked: draft.blocked };
  }

  async function createTag(event: FormEvent) {
    event.preventDefault();
    setBusy('create-tag');
    try { await api.createTag(toPayload(newTag)); setNewTag(emptyTag); setNotice('Tag created.'); await load(); }
    catch (err) { setNotice(err instanceof ApiError ? err.message : 'Could not create the tag.'); }
    finally { setBusy(''); }
  }

  async function saveTag(tag: Tag) {
    const draft = editing[tag.id] || draftFor(tag);
    setBusy(`tag-${tag.id}`);
    try {
      const payload = tag.is_system
        ? { name: draft.name.trim(), description: draft.description.trim() }
        : { name: draft.name.trim(), description: draft.description.trim(), aliases: toPayload(draft).aliases, base_weight: Number(draft.base_weight), blocked: draft.blocked };
      await api.updateTag(tag.id, payload);
      setNotice(`${tag.name} updated.`);
      setEditing(current => { const next = { ...current }; delete next[tag.id]; return next; });
      await load();
    } catch (err) { setNotice(err instanceof ApiError ? err.message : 'Could not save the tag.'); }
    finally { setBusy(''); }
  }

  async function savePreferences(event: FormEvent) {
    event.preventDefault();
    setBusy('preferences');
    try { await api.updatePreferences(preferences); setNotice('Interest preferences saved. The team will share the updated tag weights.'); }
    catch (err) { setNotice(err instanceof ApiError ? err.message : 'Could not save interest preferences.'); }
    finally { setBusy(''); }
  }

  if (loading) return <div className="page"><LoadingBlock /></div>;
  if (error && !settings) return <div className="page"><ErrorState message={error} onRetry={load} /></div>;
  const scoring = settings?.scoring || {};
  const providers = settings?.providers || {};

  return <div className={`page ${styles.root}`}>
    <header className="page-header"><div><p className="eyebrow">Workspace / Settings</p><h1>{settingsConfig.title}</h1><p className={`lede ${styles.headerDescription}`}>{settingsConfig.description}</p></div><div className="header-actions"><Link className="button button-secondary" href="/workflow"><Settings2 size={14} />Workflow configuration</Link><Button variant="secondary" onClick={load}><RefreshCcw size={15} />Refresh configuration</Button></div></header>
    {notice && <div className={`stat-note ${styles.notice}`} role="status" aria-live="polite">{notice}</div>}
    <div className={styles.settingsGrid}><nav className={styles.settingsNav} aria-label="Settings categories"><button className={tab === 'sources' ? styles.active : ''} onClick={() => setTab('sources')}><Database size={14} style={{ verticalAlign: '-3px', marginRight: 7 }} />Source health</button><button className={tab === 'providers' ? styles.active : ''} onClick={() => setTab('providers')}><KeyRound size={14} style={{ verticalAlign: '-3px', marginRight: 7 }} />Service status</button><button className={tab === 'scoring' ? styles.active : ''} onClick={() => setTab('scoring')}><Gauge size={14} style={{ verticalAlign: '-3px', marginRight: 7 }} />Scoring weights</button><button className={tab === 'tags' ? styles.active : ''} onClick={() => setTab('tags')}><TagsIcon size={14} style={{ verticalAlign: '-3px', marginRight: 7 }} />Interest tags</button>{isAdmin && <button className={tab === 'deployment' ? styles.active : ''} onClick={() => setTab('deployment')}>Deployment and system</button>}</nav><div>
      {tab === 'deployment' && isAdmin && <Deployment/>}
      {tab === 'sources' && <Panel title="Configured sources" action={<span style={{ color: 'var(--muted)', fontSize: 11 }}>{sources.length} sources</span>}>{sources.length === 0 ? <EmptyState title="No sources configured" body="Sources are configured on the server. The browser does not accept arbitrary collection URLs." /> : sources.map(source => <div className={styles.settingRow} key={source.id}><div><strong>{source.name}</strong><p>{source.kind} · {source.url} · {source.error || `Every ${Math.round(source.interval_seconds / 60)} minutes`}</p></div><div className={styles.sourceActions}><Button variant="secondary" loading={busy === `collect-${source.id}`} onClick={() => collect(source)}>Collect now</Button><button className={`${styles.toggle} ${source.enabled ? styles.toggleOn : ''}`} aria-label={`${source.name} ${source.enabled ? 'enabled' : 'disabled'}`} disabled={busy === source.id} onClick={() => toggle(source)}><span /></button></div></div>)}</Panel>}
      {tab === 'providers' && <Panel title="Runtime capabilities"><div className={styles.providerList}><div className={styles.settingRow}><div><strong>Research / content model</strong><p>The LLM provider and model are configured through server environment variables.</p></div><span className={`provider-state ${providers.llm?.configured ? 'ready' : 'missing'}`}>{providers.llm?.configured ? `Configured · ${providers.llm.model || 'Unnamed model'}` : providers.llm?.message || 'NotConfigured'}</span></div><div className={styles.settingRow}><div><strong>Vector search</strong><p>Groups similar events. Embeddings are generated on the server, never in the browser.</p></div><span className={`provider-state ${providers.embedding?.configured ? 'ready' : 'missing'}`}>{providers.embedding?.configured ? `Configured · ${providers.embedding.model || 'Unnamed model'}` : providers.embedding?.message || 'NotConfigured'}</span></div><div className={styles.settingRow}><div><strong>Media alignment / ASR</strong><p>Accepts only server-generated upload IDs and storage paths.</p></div><span className={`provider-state ${providers.asr?.configured ? 'ready' : 'missing'}`}>{providers.asr?.configured ? 'Configured' : providers.asr?.message || 'NotConfigured'}</span></div>{(['ntfy', 'search'] as const).map(key => <div className={styles.settingRow} key={key}><div><strong>{key === 'ntfy' ? 'ntfy notifications' : 'Free research sources'}</strong><p>{providers[key]?.message}</p></div><span className={`provider-state ${providers[key]?.configured ? 'ready' : 'missing'}`}>{providers[key]?.configured ? 'Configured (not yet verified)' : 'Not configured'}</span></div>)}</div><div className="report-section"><h3>Quota and usage</h3><p className="stat-note">Uses existing gateway quota with no automatic PAYG fallback. Unknown cost does not mean zero cost.</p>{Object.entries(settings?.budget || {}).length ? <div className={styles.budgetList}>{Object.entries(settings?.budget || {}).map(([key, value]) => <div className={styles.settingRow} key={key}><div><strong>{key}</strong><p>Provided by server budget records</p></div><span className="provider-state">{value == null ? '—' : String(value)}</span></div>)}</div> : <p className="stat-note">No budget data has been provided by the server.</p>}</div></Panel>}
      {tab === 'scoring' && <Panel title="Scoring weights" action={<Settings2 size={16} color="var(--muted)" />}><p className="stat-note">Only administrators can save changes. Weights must be numeric and sum to 1.</p>{Object.entries(scoring).length ? Object.entries(scoring).map(([key, value]) => <div className={styles.weightRow} key={key}><span>{key}</span><input disabled={!isAdmin} className={styles.range} type="range" min="0" max="1" step="0.01" value={value} onChange={event => setSettings(current => current ? { ...current, scoring: { ...current.scoring, [key]: Number(event.target.value) } } : current)} /><b className={styles.weightValue}>{value.toFixed(2)}</b></div>) : <EmptyState title="No scoring weights" body="Scoring configuration is provided by the server." />}<div className="panel-actions">{isAdmin && <Button loading={busy === 'scoring'} onClick={async () => { setBusy('scoring'); try { await api.updateScoring(settings?.scoring || {}); setNotice('Scoring weights saved.'); } catch (err) { setNotice(err instanceof ApiError ? err.message : 'Could not save scoring weights.'); } finally { setBusy(''); } }}><Save size={14} />Save weights</Button>}</div></Panel>}
      {tab === 'tags' && <div className={styles.tagSettingsStack}><Panel title="Team interest preferences" action={<span className="provider-state">{isAdmin ? 'Editable by administrators' : 'Read-only'}</span>}><p className="stat-note">Tag weights learn from team upvotes and downvotes; they do not verify facts. Interest filtering controls collection and notifications. Unclassified events are sampled at the exploration rate to help discover new topics.</p><form onSubmit={savePreferences} className={styles.preferenceGrid}><label className="form-label"><input type="checkbox" checked={preferences.enabled} disabled={!isAdmin} onChange={event => setPreferences({ ...preferences, enabled: event.target.checked })} /> Enable interest filtering (collection and notifications)</label><label className="form-label">Minimum interest score<input className="text-input" type="number" step="0.01" value={preferences.threshold} disabled={!isAdmin} onChange={event => setPreferences({ ...preferences, threshold: Number(event.target.value) })} /></label><label className="form-label">Exploration rate<input className="text-input" type="number" min="0" max="1" step="0.01" value={preferences.exploration_rate} disabled={!isAdmin} onChange={event => setPreferences({ ...preferences, exploration_rate: Number(event.target.value) })} /><small>Defaults to 0.10 (10%); can be set to 0.</small></label>{isAdmin && <div className="panel-actions"><Button type="submit" loading={busy === 'preferences'}><Save size={14} />Save interest preferences</Button></div>}</form></Panel><Panel title="Tags" action={<span style={{ color: 'var(--muted)', fontSize: 11 }}>{tags.length} tags</span>}><p className="stat-note">Administrators can create, edit, and block tags. Editors and viewers can see tags, weights, and team feedback counts.</p>{tags.length === 0 ? <EmptyState title="No tags yet" body="An administrator can create an initial set of tags so future events can be classified and their weights learned." /> : <div className={styles.tagList}>{tags.map(tag => { const draft = editing[tag.id] || draftFor(tag); return <div className={`${styles.tagRow} ${tag.blocked ? styles.tagRowBlocked : ''}`} key={tag.id}><div className={styles.tagRowMain}><div className={styles.tagRowTitle}><strong>{tag.name}</strong><code>{tag.slug}</code>{tag.is_system && <span className={styles.tagSystem}>System</span>}{tag.blocked && <span className={styles.tagBlocked}>Blocked</span>}</div><p>{tag.description || 'No description'}{tag.aliases.length ? ` · Aliases: ${tag.aliases.join(', ')}` : ''}</p><small>Current weight {tag.weight.toFixed(2)} · Base {tag.base_weight.toFixed(2)} · Team upvotes {tag.positive} / downvotes {tag.negative}</small></div>{isAdmin && <div className={styles.tagRowEditor}><input aria-label={`${tag.name} name`} className="text-input" value={draft.name} onChange={event => setEditing({ ...editing, [tag.id]: { ...draft, name: event.target.value } })} /><input aria-label={`${tag.name} aliases`} className="text-input" value={draft.aliases} disabled={tag.is_system} onChange={event => setEditing({ ...editing, [tag.id]: { ...draft, aliases: event.target.value } })} placeholder="Aliases, separated by commas" /><label className="form-label">Base weight<input aria-label={`${tag.name} base weight`} className="text-input" type="number" min="0" max="10" step="0.01" value={draft.base_weight} disabled={tag.is_system} onChange={event => setEditing({ ...editing, [tag.id]: { ...draft, base_weight: event.target.value } })} /></label><label className={styles.tagCheck}><input aria-label={`Block ${tag.name}`} type="checkbox" checked={draft.blocked} disabled={tag.is_system} onChange={event => setEditing({ ...editing, [tag.id]: { ...draft, blocked: event.target.checked } })} />Block</label><Button variant="secondary" loading={busy === `tag-${tag.id}`} onClick={() => saveTag(tag)}>Save</Button></div>}</div>; })}</div>}</Panel>{isAdmin && <Panel title="New tag" action={<Plus size={16} color="var(--muted)" />}><form onSubmit={createTag} className={styles.tagCreateForm}><label className="form-label">Slug<input className="text-input" required pattern="[a-z0-9][a-z0-9-]*" value={newTag.slug} onChange={event => setNewTag({ ...newTag, slug: event.target.value })} placeholder="For example, ai-agents" /></label><label className="form-label">Name<input className="text-input" required value={newTag.name} onChange={event => setNewTag({ ...newTag, name: event.target.value })} /></label><label className="form-label">Description<input className="text-input" value={newTag.description} onChange={event => setNewTag({ ...newTag, description: event.target.value })} /></label><label className="form-label">Aliases<input className="text-input" value={newTag.aliases} onChange={event => setNewTag({ ...newTag, aliases: event.target.value })} placeholder="Comma-separated" /></label><label className="form-label">Base weight<input className="text-input" type="number" min="0" step="0.01" value={newTag.base_weight} onChange={event => setNewTag({ ...newTag, base_weight: event.target.value })} /></label><label className={styles.tagCheck}><input type="checkbox" checked={newTag.blocked} onChange={event => setNewTag({ ...newTag, blocked: event.target.checked })} />Block after creation</label><Button type="submit" loading={busy === 'create-tag'}><Plus size={14} />Create tag</Button></form></Panel>}</div>}
    </div></div>
  </div>;
}
