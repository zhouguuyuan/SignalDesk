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
  return <Panel title="主题与来源">
    <div className={styles['workflow-link-row']}><span className="stat-note">主题决定收集什么，来源适配器决定如何采集。</span><Link className="button button-ghost" href="/settings"><ExternalLink size={14} />来源管理</Link></div>
    <label className="form-label">应用主题预设<select className={['select-input', styles['workflow-full-input']].join(' ')} value="" onChange={event => applyTopicPreset(event.target.value)} disabled={!editable}><option value="">选择预设，复制后可继续修改</option>{catalog.topic_presets.map(preset => <option key={preset.id} value={preset.id}>{preset.name}</option>)}</select></label>
    <p className="stat-note">预设仅替换当前主题草稿；不会改变模型、预算授权、创建来源或触发采集。</p>
    <div className={styles['topic-fields']}>
      <label className="form-label">主题 ID<input className="text-input" value={topic.id} onChange={event => updateTopic({ id: event.target.value })} disabled={!editable} /></label>
      <label className="form-label">主题名称<input id="topic-name" className="text-input" value={topic.name} onChange={event => updateTopic({ name: event.target.value })} disabled={!editable} /></label>
      <label className="form-label">选择策略<select className="select-input" value={topic.selection_strategy} onChange={event => updateTopic({ selection_strategy: event.target.value as SelectionStrategy, categories: [] })} disabled={!editable}>{catalog.strategies.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <label className="form-label">最低重要性（关键词策略不适用）<small className={styles['field-hint']}>未知的重要性保持未知，不会视为评分或通知许可。</small><input className="text-input" type="number" min="0" max="100" step="1" value={topic.minimum_importance} onChange={event => updateTopic({ minimum_importance: Number(event.target.value) })} disabled={!editable} /></label>
      {(['include', 'exclude', 'tags'] as const).map(name => <label className="form-label" key={name}>{name === 'include' ? '包含词（逗号分隔）' : name === 'exclude' ? '排除词（逗号分隔）' : '标签（逗号分隔）'}<input className="text-input" value={topicDrafts[name]} onChange={event => commitTopicTerms(name, event.target.value)} disabled={!editable} /></label>)}
    </div>
    <p className="stat-note">{strategy?.description}</p>
    <fieldset className={styles['source-check-list']}><legend className="form-label">入选类别</legend>
      <label className={styles['source-check']}><input type="checkbox" checked={topic.categories.length === 0} disabled={!editable} onChange={event => updateTopic({ categories: event.target.checked ? [] : strategy?.categories.map(item => item.id) ?? [] })} />所有支持类别（不额外限制）</label>
      {strategy?.categories.map(category => <label className={styles['source-check']} key={category.id}><input type="checkbox" checked={topic.categories.includes(category.id)} disabled={!editable} onChange={event => updateTopic({ categories: event.target.checked ? [...topic.categories, category.id] : topic.categories.filter(id => id !== category.id) })} />{category.name}</label>)}
    </fieldset>
    <div className="form-group"><label className="form-label" htmlFor="topic-query">检索表达式</label><textarea id="topic-query" className={['textarea', styles['compact-textarea']].join(' ')} value={topic.query} onChange={event => updateTopic({ query: event.target.value })} disabled={!editable} /><p className="stat-note">检索表达式仅传给支持查询的适配器；固定订阅仍正常采集，并在本地按主题筛选。</p></div>
    <fieldset className={styles['source-check-list']}><legend className="form-label">来源范围</legend>
      <label className={styles['source-check']}><input type="checkbox" checked={topic.source_ids === null} disabled={!editable} onChange={event => updateTopic({ source_ids: event.target.checked ? null : [] })} />所有来源（含今后新增来源）</label>
      {sources.length ? sources.map(source => <label className={styles['source-check']} key={source.id}><input type="checkbox" checked={topic.source_ids === null || topic.source_ids.includes(source.id)} disabled={!editable} onChange={event => {
        const ids = topic.source_ids === null ? sources.map(item => item.id).filter(id => id !== source.id) : event.target.checked ? [...topic.source_ids, source.id] : topic.source_ids.filter(id => id !== source.id);
        updateTopic({ source_ids: ids });
      }} />{source.name}<small>{capability(source.kind)?.supports_query ? '支持源端查询' : '固定来源 · 本地筛选'}</small></label>) : <span className="stat-note">暂无可选来源，请先在设置中配置。</span>}
    </fieldset>
    <form className={styles['source-create-form']} onSubmit={createCustomSource}>
      <div className={styles['source-create-heading']}><strong>添加公开来源</strong><span className="provider-state">仅限管理员 · 服务端会校验公开地址</span></div>
      <div className={styles['source-create-grid']}>
        <label className="form-label">名称<input className="text-input" required value={sourceDraft.name} onChange={event => setSourceDraft({ ...sourceDraft, name: event.target.value })} disabled={!editable} placeholder="例如：团队 RSS" /></label>
        <label className="form-label">URL<input className="text-input" required type="url" value={sourceDraft.url} onChange={event => setSourceDraft({ ...sourceDraft, url: event.target.value })} disabled={!editable} placeholder="https://example.com/feed.xml" /></label>
        <label className="form-label">类型<select className="select-input" value={sourceDraft.kind} onChange={event => setSourceDraft({ ...sourceDraft, kind: event.target.value as typeof sourceDraft.kind })} disabled={!editable}>{creatable.map(adapter => <option key={adapter.kind} value={adapter.kind}>{adapter.name}</option>)}</select></label>
        <label className="form-label">间隔（秒）<input className="text-input" required type="number" min="60" max="86400" value={sourceDraft.interval_seconds} onChange={event => setSourceDraft({ ...sourceDraft, interval_seconds: Number(event.target.value) })} disabled={!editable} /></label>
      </div>
      <label className={styles['source-check']}><input type="checkbox" checked={sourceDraft.allow_http} onChange={event => setSourceDraft({ ...sourceDraft, allow_http: event.target.checked })} disabled={!editable} />允许 HTTP（默认关闭）</label>
      {isAdmin && <Button type="submit" loading={sourceBusy} disabled={!editable || !creatable.length}>添加来源</Button>}
    </form>
  </Panel>;
}
