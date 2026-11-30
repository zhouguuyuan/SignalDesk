'use client';

import Link from 'next/link';
import { ArrowLeft, ExternalLink, FileText, History, RefreshCcw, ShieldCheck, Tag as TagIcon, ThumbsDown, ThumbsUp } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { useParams } from 'next/navigation';
import { api, ApiError } from '@/lib/api';
import type { EventDetail, Tag } from '@/lib/types';
import { formatDate, formatScore } from '@/lib/format';
import { Button, ErrorState, LoadingBlock, Panel, ScorePill, StatusBadge } from '@/components/ui';
import { usePolling } from '@/components/polling';
import { MediaUpload } from '@/components/media-upload';

type ResearchScope = {
  fetchedPages?: number;
  failedSearches?: number;
  failedFetches?: number;
  unfetchedCandidates?: number;
  limitations: string[];
};

function readCount(value: unknown) {
  return typeof value === 'number' && Number.isFinite(value) ? value : undefined;
}

function readStrings(value: unknown) {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : [];
}

function getResearchScope(technicalAnalysis?: Record<string, unknown>): ResearchScope | null {
  const raw = technicalAnalysis?._research_scope;
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null;
  const scope = raw as Record<string, unknown>;
  return {
    fetchedPages: readCount(scope.fetched_pages),
    failedSearches: readCount(scope.failed_searches),
    failedFetches: readCount(scope.failed_fetches),
    unfetchedCandidates: readCount(scope.unfetched_candidates),
    limitations: readStrings(scope.limitations),
  };
}

export default function EventDetailPage() {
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
      setError(err instanceof ApiError ? err.message : '读取事件详情失败。');
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => { load(); api.tags().then(result => setTagCatalog(result.items || [])).catch(() => undefined); api.me().then(user => setRole(user.role)).catch(() => undefined); }, [load]);
  usePolling(load, 30000, true);

  async function action(name: string, fn: () => Promise<unknown>) {
    setBusy(name);
    try {
      await fn();
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '操作失败。');
    } finally {
      setBusy('');
    }
  }

  async function saveTags() {
    await action('tags', () => api.updateEventTags(id, selectedTagIds));
  }

  if (loading) return <div className="page"><LoadingBlock /></div>;
  if (error && !data) return <div className="page"><ErrorState message={error} onRetry={load} /></div>;
  if (!data) return null;

  const { event, articles = [], snapshots = [], report, project, plan, artifacts = [], jobs = [] } = data;
  const maxSnapshot = Math.max(...snapshots.map((item) => item.score || 0), 1);
  const researchScope = report ? getResearchScope(report.technical_analysis) : null;

  return <div className="page">
    <div style={{ marginBottom: 20 }}><Link href="/radar" className="button button-ghost"><ArrowLeft size={15} />回到雷达</Link></div>
    <header className="page-header">
      <div className="detail-title"><div><p className="eyebrow">事件详情 / {event.event_type || 'breaking_news'}</p><h1>{event.title}</h1><div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}><StatusBadge status={event.status} /><span style={{ color: 'var(--muted)', fontSize: 11 }}>首次发现 {formatDate(event.first_seen_at)}</span><span style={{ color: 'var(--muted)', fontSize: 11 }}>修订 {event.revision ?? '—'}</span></div></div></div>
      <div className="header-actions"><ScorePill value={event.score} /><Button variant="secondary" loading={busy === 'claim'} disabled={event.can_claim === false || !!event.owner_id} onClick={() => action('claim', () => api.claim(event.id))}>{event.owner_id ? `已由 ${event.owner_name || '团队成员'} 认领` : '确认制作并认领'}</Button><Button variant="secondary" loading={busy === 'observe'} onClick={() => action('observe', () => api.decision(event.id, 'observe'))}>观察</Button><Button variant="danger" loading={busy === 'ignore'} onClick={() => action('ignore', () => api.decision(event.id, 'ignore'))}>忽略</Button></div>
    </header>
    {!event.owner_id && <p className="stat-note">查看通知不会开工。团队成员确认制作并认领后，才自动启动研究、PPT 和口播任务。</p>}
    {error && <div style={{ marginBottom: 16 }}><ErrorState message={error} /></div>}
    <div className="detail-grid">
      <div className="detail-main">
        <Panel title="事件摘要"><p className="detail-summary">{event.summary || '后端尚未提供摘要。请先查看来源，研究任务完成后这里会出现带证据的摘要。'}</p><div className="coverage-row"><span>评分覆盖度</span><div className="coverage-bar"><span style={{ width: `${Math.round((event.score_coverage || 0) * 100)}%` }} /></div><b>{event.score_coverage == null ? '—' : `${Math.round(event.score_coverage * 100)}%`}</b></div></Panel>
        <Panel title="团队兴趣反馈" action={<span className="provider-state">所有成员共享</span>}><div className="interest-summary"><div><span className="provider-state" title="团队兴趣权重，中立值为 1">{event.interest_score == null ? '待分类' : `×${event.interest_score.toFixed(2)}`}</span><p className="stat-note">{event.exploring ? '探索展示：用于发现新主题' : event.interest_allowed === false ? '兴趣分低于当前门槛' : '当前兴趣排序可见'}</p></div><div className="feedback-actions feedback-actions-large"><button className={`feedback-button ${event.my_feedback === 1 ? 'active' : ''}`} aria-label={event.my_feedback === 1 ? '撤销点赞' : '点赞'} disabled={role === 'viewer'} onClick={() => action('feedback-up', () => api.feedback(event.id, event.my_feedback === 1 ? 0 : 1))}><ThumbsUp size={16} />点赞 <span>{event.feedback?.likes || 0}</span></button><button className={`feedback-button ${event.my_feedback === -1 ? 'negative' : ''}`} aria-label={event.my_feedback === -1 ? '撤销点踩' : '点踩'} disabled={role === 'viewer'} onClick={() => action('feedback-down', () => api.feedback(event.id, event.my_feedback === -1 ? 0 : -1))}><ThumbsDown size={16} />点踩 <span>{event.feedback?.dislikes || 0}</span></button></div></div><p className="interest-reason"><strong>学习原因：</strong>{event.interest_reason || '暂无标签学习解释。'} <span>点赞只表示团队偏好，不代表内容已核验。</span></p></Panel>
        <Panel title="事件标签" action={<span className="provider-state">最多选择 3 个</span>}><div className="event-tags event-tags-large">{event.tags?.filter(tag => tag.slug !== 'unknown').length ? event.tags.filter(tag => tag.slug !== 'unknown').map(tag => <span className="tag-chip" key={tag.id}>{tag.name}</span>) : <span className="tag-unknown">未分类：请先补标签，也可先存票再归因。</span>}</div>{tagCatalog.length ? <div className="tag-picker">{tagCatalog.filter(tag => !tag.blocked && !tag.is_system).map(tag => <label className={`tag-option ${selectedTagIds.includes(tag.id) ? 'selected' : ''}`} key={tag.id}><input type="checkbox" checked={selectedTagIds.includes(tag.id)} disabled={role === 'viewer' || (!selectedTagIds.includes(tag.id) && selectedTagIds.length >= 3)} onChange={event => setSelectedTagIds(current => event.target.checked ? [...current, tag.id].slice(0, 3) : current.filter(id => id !== tag.id))} />{tag.name}</label>)}</div> : <p className="stat-note">标签表暂时不可用。</p>}<div className="panel-actions"><Button variant="secondary" loading={busy === 'tags'} onClick={saveTags} disabled={role === 'viewer' || selectedTagIds.length > 3}><TagIcon size={14} />保存标签更正</Button></div></Panel>
        <MediaUpload eventId={event.id} jobs={jobs} onRefresh={load} />
        <Panel title="来源证据" action={<span style={{ color: 'var(--muted)', fontSize: 11 }}>{articles.length} 条</span>}>
          {articles.length ? <div className="source-list">{articles.map((article) => <article className="source-card" key={article.id}><a href={article.url} target="_blank" rel="noreferrer">{article.title}<ExternalLink size={12} style={{ verticalAlign: '-2px', marginLeft: 5 }} /></a><p>{article.content ? article.content.slice(0, 180) : '来源正文尚未同步。'}</p><small>{article.source_id || '未知来源'} · 发现于 {formatDate(article.discovered_at || article.published_at, true)}</small></article>)}</div> : <div className="empty-state"><FileText size={22} /><h3>还没有关联来源</h3><p>等待采集任务完成，或检查设置中的来源状态。</p></div>}
        </Panel>
        <Panel title="研究报告" action={report ? <StatusBadge status="success" /> : <Button variant="secondary" loading={busy === 'research'} onClick={() => action('research', () => api.research(event.id))}><RefreshCcw size={14} />开始研究</Button>}>
          {report ? <>
            <p className="detail-summary">{report.summary}</p>
            {(report.confirmed_facts || []).length > 0 && <div className="report-section"><h3><ShieldCheck size={15} style={{ verticalAlign: '-3px', marginRight: 5 }} />已确认事实</h3><div className="fact-list">{report.confirmed_facts?.map((fact) => <div className="fact" key={fact.id}><span className="confirmed-mark"><ShieldCheck size={12} /></span><div><b>{fact.text}</b><small>来源：{fact.source_ids.join('、')}</small></div></div>)}</div></div>}
            {(report.unconfirmed_claims || []).length > 0 && <div className="report-section"><h3>待核实说法</h3><div className="fact-list">{report.unconfirmed_claims?.map((fact) => <div className="fact" key={fact.id}><span style={{ color: 'var(--amber)' }}>○</span><div><b>{fact.text}</b><small>状态：{fact.status}</small></div></div>)}</div></div>}
            {researchScope && <div className="report-section"><h3>研究范围</h3><p className="stat-note" style={{ margin: 0 }}>已抓取页面 {researchScope.fetchedPages ?? '—'} · 失败搜索 {researchScope.failedSearches ?? '—'} · 失败抓取 {researchScope.failedFetches ?? '—'} · 未抓候选 {researchScope.unfetchedCandidates ?? '—'}</p>{researchScope.limitations.length > 0 && <small style={{ color: 'var(--muted)', display: 'block', marginTop: 6 }}>限制：{researchScope.limitations.join('；')}</small>}</div>}
          </> : <div className="empty-state"><RefreshCcw size={22} /><h3>研究尚未生成</h3><p>开始研究会创建异步任务。未配置 LLM 时会明确显示配置缺失，不会生成假内容。</p></div>}
        </Panel>
      </div>
      <aside className="detail-side">
        <Panel title="传播历史" action={<History size={16} color="var(--muted)" />}>{snapshots.length ? <><div className="history-chart">{snapshots.map((snapshot) => <div className="history-bar" key={snapshot.id} style={{ height: `${Math.max(8, ((snapshot.score || 0) / maxSnapshot) * 100)}%` }} title={`${formatScore(snapshot.score)} · ${formatDate(snapshot.created_at, true)}`}><span>{formatDate(snapshot.created_at)}</span></div>)}</div><p className="stat-note" style={{ marginTop: 28 }}>每根柱代表一次评分快照。未知分数保留为空，不计入高度。</p></> : <div className="empty-state"><p>暂无历史快照</p></div>}</Panel>
        <Panel title="工作流"><div className="job-list">{jobs.length ? jobs.map((job) => <div className="job-item" key={job.id}><div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}><b style={{ fontSize: 12 }}>{job.kind}</b><StatusBadge status={job.status} /></div><p className="stat-note">{job.kind === 'align' ? `尝试 ${job.attempts || 0} 次` : (job.error || `尝试 ${job.attempts || 0} 次`)}</p>{['failed', 'blocked'].includes(job.status) && <Button variant="secondary" onClick={() => action(`job-${job.id}`, () => api.retryJob(job.id))}>重试</Button>}</div>) : <p className="stat-note">暂无任务记录</p>}</div></Panel>
        <Panel title="内容项目"><div className="mini-stat"><div><strong>{project?.current_version ?? '—'}</strong><small>当前版本</small></div>{plan && <span className="status-badge status-ready"><span className="status-dot" />已有分镜</span>}</div>{project && <Link href={`/factory/${project.id}?event=${event.id}`} className="button button-primary" style={{ marginTop: 14, width: '100%' }}>打开内容工厂</Link>}{!project && <p className="stat-note" style={{ marginTop: 8 }}>研究报告完成后可创建内容项目。</p>}</Panel>
        {artifacts.length > 0 && <Panel title="已生成文件"><div className="artifact-list">{artifacts.map((artifact) => <div className="artifact-row" key={artifact.id}><span>{artifact.kind}{artifact.stale && <small style={{ color: 'var(--amber)', marginLeft: 6 }}>旧版本</small>}</span><Link href={`/api/artifacts/${artifact.id}/download`} className="button button-ghost">下载</Link></div>)}</div></Panel>}
      </aside>
    </div>
  </div>;
}
