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
      setError(err instanceof ApiError ? err.message : '读取设置失败。');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  async function toggle(source: Source) {
    setBusy(source.id);
    try { await api.updateSource(source.id, { enabled: !source.enabled }); await load(); }
    catch (err) { setNotice(err instanceof ApiError ? err.message : '来源更新失败。'); }
    finally { setBusy(''); }
  }

  async function collect(source: Source) {
    setBusy(`collect-${source.id}`);
    try { await api.collectSource(source.id); setNotice(`已提交「${source.name}」采集任务。`); }
    catch (err) { setNotice(err instanceof ApiError ? err.message : '采集任务提交失败。'); }
    finally { setBusy(''); }
  }

  function toPayload(draft: TagDraft) {
    return { slug: draft.slug.trim(), name: draft.name.trim(), description: draft.description.trim(), aliases: draft.aliases.split(',').map(value => value.trim()).filter(Boolean), base_weight: Number(draft.base_weight), blocked: draft.blocked };
  }

  async function createTag(event: FormEvent) {
    event.preventDefault();
    setBusy('create-tag');
    try { await api.createTag(toPayload(newTag)); setNewTag(emptyTag); setNotice('标签已创建。'); await load(); }
    catch (err) { setNotice(err instanceof ApiError ? err.message : '创建标签失败。'); }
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
      setNotice(`「${tag.name}」已更新。`);
      setEditing(current => { const next = { ...current }; delete next[tag.id]; return next; });
      await load();
    } catch (err) { setNotice(err instanceof ApiError ? err.message : '保存标签失败。'); }
    finally { setBusy(''); }
  }

  async function savePreferences(event: FormEvent) {
    event.preventDefault();
    setBusy('preferences');
    try { await api.updatePreferences(preferences); setNotice('兴趣策略已保存，团队将共用新的标签权重。'); }
    catch (err) { setNotice(err instanceof ApiError ? err.message : '保存兴趣策略失败。'); }
    finally { setBusy(''); }
  }

  if (loading) return <div className="page"><LoadingBlock /></div>;
  if (error && !settings) return <div className="page"><ErrorState message={error} onRetry={load} /></div>;
  const scoring = settings?.scoring || {};
  const providers = settings?.providers || {};

  return <div className={`page ${styles.root}`}>
    <header className="page-header"><div><p className="eyebrow">工作台 / 设置</p><h1>{settingsConfig.title}</h1><p className={`lede ${styles.headerDescription}`}>{settingsConfig.description}</p></div><div className="header-actions"><Link className="button button-secondary" href="/workflow"><Settings2 size={14} />工作流配置</Link><Button variant="secondary" onClick={load}><RefreshCcw size={15} />刷新配置</Button></div></header>
    {notice && <div className={`stat-note ${styles.notice}`} role="status" aria-live="polite">{notice}</div>}
    <div className={styles.settingsGrid}><nav className={styles.settingsNav} aria-label="设置分类"><button className={tab === 'sources' ? styles.active : ''} onClick={() => setTab('sources')}><Database size={14} style={{ verticalAlign: '-3px', marginRight: 7 }} />来源健康</button><button className={tab === 'providers' ? styles.active : ''} onClick={() => setTab('providers')}><KeyRound size={14} style={{ verticalAlign: '-3px', marginRight: 7 }} />服务状态</button><button className={tab === 'scoring' ? styles.active : ''} onClick={() => setTab('scoring')}><Gauge size={14} style={{ verticalAlign: '-3px', marginRight: 7 }} />评分权重</button><button className={tab === 'tags' ? styles.active : ''} onClick={() => setTab('tags')}><TagsIcon size={14} style={{ verticalAlign: '-3px', marginRight: 7 }} />兴趣标签</button>{isAdmin && <button className={tab === 'deployment' ? styles.active : ''} onClick={() => setTab('deployment')}>部署与系统</button>}</nav><div>
      {tab === 'deployment' && isAdmin && <Deployment/>}
      {tab === 'sources' && <Panel title="已配置来源" action={<span style={{ color: 'var(--muted)', fontSize: 11 }}>{sources.length} 个来源</span>}>{sources.length === 0 ? <EmptyState title="尚未配置来源" body="来源只能在服务端配置，前端不接受任意抓取地址。" /> : sources.map(source => <div className={styles.settingRow} key={source.id}><div><strong>{source.name}</strong><p>{source.kind} · {source.url} · {source.error || `每 ${Math.round(source.interval_seconds / 60)} 分钟`}</p></div><div className={styles.sourceActions}><Button variant="secondary" loading={busy === `collect-${source.id}`} onClick={() => collect(source)}>触发采集</Button><button className={`${styles.toggle} ${source.enabled ? styles.toggleOn : ''}`} aria-label={`${source.name} ${source.enabled ? '已启用' : '已停用'}`} disabled={busy === source.id} onClick={() => toggle(source)}><span /></button></div></div>)}</Panel>}
      {tab === 'providers' && <Panel title="运行能力"><div className={styles.providerList}><div className={styles.settingRow}><div><strong>研究 / 内容模型</strong><p>LLM 服务和模型由服务端环境变量决定。</p></div><span className={`provider-state ${providers.llm?.configured ? 'ready' : 'missing'}`}>{providers.llm?.configured ? `已配置 · ${providers.llm.model || '模型未命名'}` : providers.llm?.message || 'NotConfigured'}</span></div><div className={styles.settingRow}><div><strong>向量检索</strong><p>用于相似事件聚类，不在浏览器生成 embedding。</p></div><span className={`provider-state ${providers.embedding?.configured ? 'ready' : 'missing'}`}>{providers.embedding?.configured ? `已配置 · ${providers.embedding.model || '模型未命名'}` : providers.embedding?.message || 'NotConfigured'}</span></div><div className={styles.settingRow}><div><strong>媒体对齐 / ASR</strong><p>仅接受服务端生成的上传 ID 和 storage 路径。</p></div><span className={`provider-state ${providers.asr?.configured ? 'ready' : 'missing'}`}>{providers.asr?.configured ? '已配置' : providers.asr?.message || 'NotConfigured'}</span></div>{(['ntfy', 'search'] as const).map(key => <div className={styles.settingRow} key={key}><div><strong>{key === 'ntfy' ? 'ntfy 主通知' : '免费研究资料'}</strong><p>{providers[key]?.message}</p></div><span className={`provider-state ${providers[key]?.configured ? 'ready' : 'missing'}`}>{providers[key]?.configured ? '配置就绪（不代表已实测）' : '待配置'}</span></div>)}</div><div className="report-section"><h3>额度与用量</h3><p className="stat-note">使用已有网关额度，不自动转 PAYG。金额未知不是零费用。</p>{Object.entries(settings?.budget || {}).length ? <div className={styles.budgetList}>{Object.entries(settings?.budget || {}).map(([key, value]) => <div className={styles.settingRow} key={key}><div><strong>{key}</strong><p>由服务端预算记录提供</p></div><span className="provider-state">{value == null ? '—' : String(value)}</span></div>)}</div> : <p className="stat-note">服务端尚未提供预算数据。</p>}</div></Panel>}
      {tab === 'scoring' && <Panel title="评分权重" action={<Settings2 size={16} color="var(--muted)" />}><p className="stat-note">只有管理员可以保存。权重必须是数值且总和为 1。</p>{Object.entries(scoring).length ? Object.entries(scoring).map(([key, value]) => <div className={styles.weightRow} key={key}><span>{key}</span><input disabled={!isAdmin} className={styles.range} type="range" min="0" max="1" step="0.01" value={value} onChange={event => setSettings(current => current ? { ...current, scoring: { ...current.scoring, [key]: Number(event.target.value) } } : current)} /><b className={styles.weightValue}>{value.toFixed(2)}</b></div>) : <EmptyState title="没有评分权重" body="评分配置由服务端提供。" />}<div className="panel-actions">{isAdmin && <Button loading={busy === 'scoring'} onClick={async () => { setBusy('scoring'); try { await api.updateScoring(settings?.scoring || {}); setNotice('评分权重已保存。'); } catch (err) { setNotice(err instanceof ApiError ? err.message : '保存评分权重失败。'); } finally { setBusy(''); } }}><Save size={14} />保存权重</Button>}</div></Panel>}
      {tab === 'tags' && <div className={styles.tagSettingsStack}><Panel title="团队兴趣策略" action={<span className="provider-state">{isAdmin ? '管理员可编辑' : '只读'}</span>}><p className="stat-note">标签权重由团队点赞和点踩共同学习，不代表事实核验。兴趣筛选会控制采集与通知；未知事件会以探索比例抽样，避免错过新主题。</p><form onSubmit={savePreferences} className={styles.preferenceGrid}><label className="form-label"><input type="checkbox" checked={preferences.enabled} disabled={!isAdmin} onChange={event => setPreferences({ ...preferences, enabled: event.target.checked })} /> 启用兴趣筛选（控制采集与通知）</label><label className="form-label">最低兴趣分<input className="text-input" type="number" step="0.01" value={preferences.threshold} disabled={!isAdmin} onChange={event => setPreferences({ ...preferences, threshold: Number(event.target.value) })} /></label><label className="form-label">探索比例<input className="text-input" type="number" min="0" max="1" step="0.01" value={preferences.exploration_rate} disabled={!isAdmin} onChange={event => setPreferences({ ...preferences, exploration_rate: Number(event.target.value) })} /><small>默认 0.10（10%），可设为 0。</small></label>{isAdmin && <div className="panel-actions"><Button type="submit" loading={busy === 'preferences'}><Save size={14} />保存兴趣策略</Button></div>}</form></Panel><Panel title="标签表" action={<span style={{ color: 'var(--muted)', fontSize: 11 }}>{tags.length} 个标签</span>}><p className="stat-note">管理员可以编辑、新建和屏蔽标签；编辑和查看成员可以查看标签、权重和团队反馈计数。</p>{tags.length === 0 ? <EmptyState title="还没有标签" body="先由管理员创建一组大致标签，后续事件即可归类并学习权重。" /> : <div className={styles.tagList}>{tags.map(tag => { const draft = editing[tag.id] || draftFor(tag); return <div className={`${styles.tagRow} ${tag.blocked ? styles.tagRowBlocked : ''}`} key={tag.id}><div className={styles.tagRowMain}><div className={styles.tagRowTitle}><strong>{tag.name}</strong><code>{tag.slug}</code>{tag.is_system && <span className={styles.tagSystem}>系统</span>}{tag.blocked && <span className={styles.tagBlocked}>已屏蔽</span>}</div><p>{tag.description || '暂无描述'}{tag.aliases.length ? ` · 别名：${tag.aliases.join('、')}` : ''}</p><small>当前权重 {tag.weight.toFixed(2)} · 基础 {tag.base_weight.toFixed(2)} · 团队赞 {tag.positive} / 踩 {tag.negative}</small></div>{isAdmin && <div className={styles.tagRowEditor}><input aria-label={`${tag.name}名称`} className="text-input" value={draft.name} onChange={event => setEditing({ ...editing, [tag.id]: { ...draft, name: event.target.value } })} /><input aria-label={`${tag.name}别名`} className="text-input" value={draft.aliases} disabled={tag.is_system} onChange={event => setEditing({ ...editing, [tag.id]: { ...draft, aliases: event.target.value } })} placeholder="别名，用逗号分隔" /><label className="form-label">基础权重<input aria-label={`${tag.name}基础权重`} className="text-input" type="number" min="0" max="10" step="0.01" value={draft.base_weight} disabled={tag.is_system} onChange={event => setEditing({ ...editing, [tag.id]: { ...draft, base_weight: event.target.value } })} /></label><label className={styles.tagCheck}><input aria-label={`${tag.name}屏蔽`} type="checkbox" checked={draft.blocked} disabled={tag.is_system} onChange={event => setEditing({ ...editing, [tag.id]: { ...draft, blocked: event.target.checked } })} />屏蔽</label><Button variant="secondary" loading={busy === `tag-${tag.id}`} onClick={() => saveTag(tag)}>保存</Button></div>}</div>; })}</div>}</Panel>{isAdmin && <Panel title="新建标签" action={<Plus size={16} color="var(--muted)" />}><form onSubmit={createTag} className={styles.tagCreateForm}><label className="form-label">Slug<input className="text-input" required pattern="[a-z0-9][a-z0-9-]*" value={newTag.slug} onChange={event => setNewTag({ ...newTag, slug: event.target.value })} placeholder="例如 ai-agents" /></label><label className="form-label">名称<input className="text-input" required value={newTag.name} onChange={event => setNewTag({ ...newTag, name: event.target.value })} /></label><label className="form-label">描述<input className="text-input" value={newTag.description} onChange={event => setNewTag({ ...newTag, description: event.target.value })} /></label><label className="form-label">别名<input className="text-input" value={newTag.aliases} onChange={event => setNewTag({ ...newTag, aliases: event.target.value })} placeholder="逗号分隔" /></label><label className="form-label">基础权重<input className="text-input" type="number" min="0" step="0.01" value={newTag.base_weight} onChange={event => setNewTag({ ...newTag, base_weight: event.target.value })} /></label><label className={styles.tagCheck}><input type="checkbox" checked={newTag.blocked} onChange={event => setNewTag({ ...newTag, blocked: event.target.checked })} />创建后屏蔽</label><Button type="submit" loading={busy === 'create-tag'}><Plus size={14} />创建标签</Button></form></Panel>}</div>}
    </div></div>
  </div>;
}
