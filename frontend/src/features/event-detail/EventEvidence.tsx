import { ExternalLink, FileText, RefreshCcw, ShieldCheck, Tag as TagIcon } from 'lucide-react';
import type { Article, EventDetail, Tag } from '@/lib/types';
import { formatDate } from '@/lib/format';
import { Button, Panel, StatusBadge } from '@/components/ui';
import { MediaUpload } from '@/components/media-upload';
import { FeedbackButtons } from './EventHeader';
import styles from './feature.module.css';

function readCount(value: unknown) { return typeof value === 'number' && Number.isFinite(value) ? value : undefined; }
function readStrings(value: unknown) { return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : []; }
function researchScope(technicalAnalysis?: Record<string, unknown>) {
  const raw = technicalAnalysis?._research_scope;
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null;
  const scope = raw as Record<string, unknown>;
  return { fetchedPages: readCount(scope.fetched_pages), failedSearches: readCount(scope.failed_searches), failedFetches: readCount(scope.failed_fetches), unfetchedCandidates: readCount(scope.unfetched_candidates), limitations: readStrings(scope.limitations) };
}

export function EventEvidence({ data, role, busy, tagCatalog, selectedTagIds, setSelectedTagIds, onAction, onRefresh, showInterestSummary }: { data: EventDetail; role: string; busy: string; tagCatalog: Tag[]; selectedTagIds: string[]; setSelectedTagIds: (update: string[] | ((current: string[]) => string[])) => void; onAction: (name: string) => void; onRefresh: () => Promise<void>; showInterestSummary: boolean }) {
  const { event, articles = [], report, jobs = [] } = data;
  const scope = report ? researchScope(report.technical_analysis) : null;
  return <div className="detail-main">
    <Panel title="事件摘要"><p className={styles.detailSummary}>{event.summary || '后端尚未提供摘要。请先查看来源，研究任务完成后这里会出现带证据的摘要。'}</p><div className="coverage-row"><span>评分覆盖度</span><div className="coverage-bar"><span style={{ width: `${Math.round((event.score_coverage || 0) * 100)}%` }} /></div><b>{event.score_coverage == null ? '—' : `${Math.round(event.score_coverage * 100)}%`}</b></div></Panel>
    {showInterestSummary && <Panel title="团队兴趣反馈" action={<span className="provider-state">所有成员共享</span>}><div className={styles.interestSummary}><div><span className="provider-state" title="团队兴趣权重，中立值为 1">{event.interest_score == null ? '待分类' : `×${event.interest_score.toFixed(2)}`}</span><p className="stat-note">{event.exploring ? '探索展示：用于发现新主题' : event.interest_allowed === false ? '兴趣分低于当前门槛' : '当前兴趣排序可见'}</p></div><FeedbackButtons event={event} role={role} busy={busy} onAction={onAction} /></div><p className={styles.interestReason}><strong>学习原因：</strong>{event.interest_reason || '暂无标签学习解释。'} <span>点赞只表示团队偏好，不代表内容已核验。</span></p></Panel>}
    <Panel title="事件标签" action={<span className="provider-state">最多选择 3 个</span>}><div className={`${styles.eventTags} ${styles.eventTagsLarge}`}>{event.tags?.filter(tag => tag.slug !== 'unknown').length ? event.tags.filter(tag => tag.slug !== 'unknown').map(tag => <span className={styles.tagChip} key={tag.id}>{tag.name}</span>) : <span className={styles.tagUnknown}>未分类：请先补标签，也可先存票再归因。</span>}</div>{tagCatalog.length ? <div className={styles.tagPicker}>{tagCatalog.filter(tag => !tag.blocked && !tag.is_system).map(tag => <label className={`${styles.tagOption} ${selectedTagIds.includes(tag.id) ? styles.tagOptionSelected : ''}`} key={tag.id}><input type="checkbox" checked={selectedTagIds.includes(tag.id)} disabled={role === 'viewer' || (!selectedTagIds.includes(tag.id) && selectedTagIds.length >= 3)} onChange={event => setSelectedTagIds(event.target.checked ? [...selectedTagIds, tag.id].slice(0, 3) : selectedTagIds.filter(id => id !== tag.id))} />{tag.name}</label>)}</div> : <p className="stat-note">标签表暂时不可用。</p>}<div className="panel-actions"><Button variant="secondary" loading={busy === 'tags'} onClick={() => onAction('tags')} disabled={role === 'viewer' || selectedTagIds.length > 3}><TagIcon size={14} />保存标签更正</Button></div></Panel>
    <MediaUpload eventId={event.id} jobs={jobs} onRefresh={onRefresh} />
    <Panel title="来源证据" action={<span style={{ color: 'var(--muted)', fontSize: 11 }}>{articles.length} 条</span>}><SourceList articles={articles} /></Panel>
    <Panel title="研究报告" action={report ? <StatusBadge status="success" /> : <Button variant="secondary" loading={busy === 'research'} onClick={() => onAction('research')}><RefreshCcw size={14} />开始研究</Button>}>{report ? <><p className={styles.detailSummary}>{report.summary}</p>{(report.confirmed_facts || []).length > 0 && <div className="report-section"><h3><ShieldCheck size={15} style={{ verticalAlign: '-3px', marginRight: 5 }} />已确认事实</h3><div className={styles.factList}>{report.confirmed_facts?.map(fact => <div className={styles.fact} key={fact.id}><span className={styles.confirmedMark}><ShieldCheck size={12} /></span><div><b>{fact.text}</b><small>来源：{fact.source_ids.join('、')}</small></div></div>)}</div></div>}{(report.unconfirmed_claims || []).length > 0 && <div className="report-section"><h3>待核实说法</h3><div className={styles.factList}>{report.unconfirmed_claims?.map(fact => <div className={styles.fact} key={fact.id}><span style={{ color: 'var(--amber)' }}>○</span><div><b>{fact.text}</b><small>状态：{fact.status}</small></div></div>)}</div></div>}{scope && <div className="report-section"><h3>研究范围</h3><p className="stat-note" style={{ margin: 0 }}>已抓取页面 {scope.fetchedPages ?? '—'} · 失败搜索 {scope.failedSearches ?? '—'} · 失败抓取 {scope.failedFetches ?? '—'} · 未抓候选 {scope.unfetchedCandidates ?? '—'}</p>{scope.limitations.length > 0 && <small style={{ color: 'var(--muted)', display: 'block', marginTop: 6 }}>限制：{scope.limitations.join('；')}</small>}</div>}</> : <div className="empty-state"><RefreshCcw size={22} /><h3>研究尚未生成</h3><p>开始研究会创建异步任务。未配置 LLM 时会明确显示配置缺失，不会生成假内容。</p></div>}</Panel>
  </div>;
}

function SourceList({ articles }: { articles: Article[] }) {
  return articles.length ? <div className={styles.sourceList}>{articles.map(article => <article className="source-card" key={article.id}><a href={article.url} target="_blank" rel="noreferrer">{article.title}<ExternalLink size={12} style={{ verticalAlign: '-2px', marginLeft: 5 }} /></a><p>{article.content ? article.content.slice(0, 180) : '来源正文尚未同步。'}</p><small>{article.source_id || '未知来源'} · 发现于 {formatDate(article.discovered_at || article.published_at, true)}</small></article>)}</div> : <div className="empty-state"><FileText size={22} /><h3>还没有关联来源</h3><p>等待采集任务完成，或检查设置中的来源状态。</p></div>;
}
