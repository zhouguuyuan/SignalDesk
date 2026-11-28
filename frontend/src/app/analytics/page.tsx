'use client';

import { FormEvent, useCallback, useEffect, useMemo, useState } from 'react';
import { BarChart3, Info, RefreshCcw, Save } from 'lucide-react';
import { api, ApiError } from '@/lib/api';
import type { Analytics, Publication } from '@/lib/types';
import { formatPercent } from '@/lib/format';
import { Button, EmptyState, ErrorState, LoadingBlock, Panel } from '@/components/ui';
import { TrendChart } from '@/components/metric-chart';

type FeedbackForm = {
  event_id: string;
  platform: string;
  title: string;
  published_at: string;
  duration_seconds: string;
  production_minutes: string;
  window: string;
  views: string;
  completion_rate: string;
};

const initialFeedback: FeedbackForm = { event_id: '', platform: '抖音', title: '', published_at: '', duration_seconds: '', production_minutes: '', window: '24h', views: '', completion_rate: '' };

export default function AnalyticsPage() {
  const [analytics, setAnalytics] = useState<Analytics | null>(null);
  const [publications, setPublications] = useState<Publication[]>([]);
  const [feedback, setFeedback] = useState<FeedbackForm>(initialFeedback);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState('');
  const [pendingPublication, setPendingPublication] = useState<string | null>(null);
  const [error, setError] = useState('');
  const load = useCallback(async () => { try { const [summary, publicationData] = await Promise.all([api.analytics(), api.publications()]); setAnalytics(summary); setPublications(publicationData.items || []); setError(''); } catch (err) { setError(err instanceof ApiError ? err.message : '读取效果数据失败。'); } finally { setLoading(false); } }, []);
  useEffect(() => { load(); }, [load]);
  const [metricWindow, setMetricWindow] = useState('24h');
  const observed = useMemo(() => publications.map(publication => ({ publication,
    metric: [...(publication.metrics || [])].filter(metric => metric.window === metricWindow)
      .sort((a, b) => Date.parse(b.recorded_at) - Date.parse(a.recorded_at))[0] })), [publications, metricWindow]);
  const viewSamples = observed.flatMap(item => item.metric?.views == null ? [] : [item.metric.views]);
  const completionSamples = observed.flatMap(item => item.metric?.completion_rate == null ? [] : [item.metric.completion_rate]);
  const totalViews = viewSamples.length ? viewSamples.reduce((a, b) => a + b, 0) : null;
  const meanCompletion = completionSamples.length ? completionSamples.reduce((a, b) => a + b, 0) / completionSamples.length : null;
  const series = useMemo(() => { const values = [...observed].sort((a, b) => Date.parse(a.publication.published_at) - Date.parse(b.publication.published_at)).slice(-8);
    return { labels: values.map(item => new Date(item.publication.published_at).toLocaleDateString('zh-CN') + ' · ' + item.publication.platform),
      views: values.map(item => item.metric?.views ?? null),
      completion: values.map(item => item.metric?.completion_rate == null ? null : Math.round(item.metric.completion_rate * 100)) }; }, [observed]);
  async function submitFeedback(event: FormEvent) {
    event.preventDefault(); setSaving(true); setNotice('');
    let publicationId = pendingPublication;
    try {
      if (!publicationId) {
        const publication = await api.createPublication({ event_id: feedback.event_id, platform: feedback.platform, title: feedback.title, published_at: new Date(feedback.published_at).toISOString(), duration_seconds: Number(feedback.duration_seconds), production_minutes: Number(feedback.production_minutes) });
        publicationId = publication.id;
        setPendingPublication(publicationId);
      }
      const metric: Record<string, unknown> = { window: feedback.window };
      if (feedback.views.trim()) metric.views = Number(feedback.views);
      if (feedback.completion_rate.trim()) metric.completion_rate = Number(feedback.completion_rate) / 100;
      if (feedback.views.trim() || feedback.completion_rate.trim()) await api.addMetrics(publicationId, metric);
      setPendingPublication(null); setNotice('已录入发布记录和可用指标。'); setFeedback(initialFeedback); await load();
    } catch (err) {
      const message = err instanceof ApiError ? err.message : '录入反馈失败。';
      setNotice(publicationId ? `发布记录已保存，指标录入失败：${message}。可重试指标，不会重复创建发布记录。` : message);
    }
    finally { setSaving(false); }
  }
  function updateFeedback(field: keyof FeedbackForm, value: string) { setFeedback((current) => ({ ...current, [field]: value })); }
  if (loading) return <div className="page"><LoadingBlock /></div>;
  if (error) return <div className="page"><ErrorState message={error} onRetry={load} /></div>;
  const hasData = publications.length > 0 || (analytics?.publications ?? 0) > 0 || (analytics?.metrics_count ?? 0) > 0;
  return <div className="page"><header className="page-header"><div><p className="eyebrow">工作台 / 效果分析</p><h1>效果分析</h1><p className="lede">把发布后的真实反馈带回选题和生产决策。没有数据时，明确显示空态。</p></div><Button variant="secondary" onClick={load}><RefreshCcw size={15} />刷新数据</Button></header>{notice && <div className="connection" role="status" style={{ marginBottom: 14 }}>{notice}</div>}<Panel title="录入发布反馈" action={<span style={{ color: 'var(--muted)', fontSize: 11 }}>发布记录与指标分开保存</span>}><form onSubmit={submitFeedback}><div className="settings-grid" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 14 }}><div className="form-group"><label className="form-label" htmlFor="feedback-event">事件 ID</label><input id="feedback-event" disabled={Boolean(pendingPublication)} className="text-input" required placeholder="粘贴事件 ID" value={feedback.event_id} onChange={(event) => updateFeedback('event_id', event.target.value)} /></div><div className="form-group"><label className="form-label" htmlFor="feedback-platform">平台</label><select id="feedback-platform" disabled={Boolean(pendingPublication)} className="select-input" style={{ width: '100%' }} value={feedback.platform} onChange={(event) => updateFeedback('platform', event.target.value)}><option>抖音</option><option>哔哩哔哩</option><option>视频号</option><option>YouTube</option><option>其他</option></select></div><div className="form-group"><label className="form-label" htmlFor="feedback-title">发布标题</label><input id="feedback-title" disabled={Boolean(pendingPublication)} className="text-input" required value={feedback.title} onChange={(event) => updateFeedback('title', event.target.value)} /></div><div className="form-group"><label className="form-label" htmlFor="feedback-published">发布时间</label><input id="feedback-published" disabled={Boolean(pendingPublication)} className="text-input" type="datetime-local" required value={feedback.published_at} onChange={(event) => updateFeedback('published_at', event.target.value)} /></div><div className="form-group"><label className="form-label" htmlFor="feedback-duration">视频时长（秒）</label><input id="feedback-duration" disabled={Boolean(pendingPublication)} className="text-input" type="number" min="1" required value={feedback.duration_seconds} onChange={(event) => updateFeedback('duration_seconds', event.target.value)} /></div><div className="form-group"><label className="form-label" htmlFor="feedback-production">制作耗时（分钟）</label><input id="feedback-production" disabled={Boolean(pendingPublication)} className="text-input" type="number" min="0.1" step="0.1" required value={feedback.production_minutes} onChange={(event) => updateFeedback('production_minutes', event.target.value)} /></div><div className="form-group"><label className="form-label" htmlFor="feedback-window">指标观察窗口</label><select id="feedback-window" className="select-input" value={feedback.window} onChange={event => updateFeedback('window', event.target.value)}><option value="1h">1 小时</option><option value="24h">24 小时</option><option value="7d">7 天</option></select></div><div className="form-group"><label className="form-label" htmlFor="feedback-views">播放量（可选）</label><input id="feedback-views" className="text-input" type="number" min="0" value={feedback.views} onChange={(event) => updateFeedback('views', event.target.value)} /></div><div className="form-group"><label className="form-label" htmlFor="feedback-completion">完成率 %（可选）</label><input id="feedback-completion" className="text-input" type="number" min="0" max="100" step="0.1" value={feedback.completion_rate} onChange={(event) => updateFeedback('completion_rate', event.target.value)} /></div></div><div className="panel-actions"><Button type="submit" loading={saving}><Save size={14} />{pendingPublication ? '重试指标' : '录入反馈'}</Button>{pendingPublication && <Button type="button" variant="secondary" onClick={() => { setPendingPublication(null); setFeedback(initialFeedback); setNotice('已保存的发布记录仍保留，可录入另一条发布。'); load(); }}>保留记录，录入另一条</Button>}</div></form></Panel>{!hasData ? <div style={{ marginTop: 17 }}><EmptyState icon={<BarChart3 size={24} />} title="还没有发布反馈" body="完成发布登记并录入平台指标后，这里会显示描述统计。当前没有演示数据。" /></div> : <><div className="analytics-grid" style={{ marginTop: 17 }}><div className="metric-card"><span>发布数</span><strong>{analytics?.publications ?? publications.length}</strong></div><div className="metric-card"><span>已记录播放量（{metricWindow}）</span><strong>{totalViews == null ? '—' : totalViews.toLocaleString('zh-CN')}</strong><small>{viewSamples.length} / {publications.length} 条有数据</small></div><div className="metric-card"><span>平均单条完成率（{metricWindow}）</span><strong>{formatPercent(meanCompletion)}</strong></div></div><div className="analytics-main"><Panel title="发布反馈趋势"><div className="form-group"><label htmlFor="metric-window">统计窗口（每条发布只取本窗口最新观测，最近 8 条发布绘图）</label><select id="metric-window" className="select-input" value={metricWindow} onChange={event => setMetricWindow(event.target.value)}><option value="1h">1 小时</option><option value="24h">24 小时</option><option value="7d">7 天</option></select></div><div className="chart-pair"><div><h3>播放量</h3><TrendChart title="播放量趋势" labels={series.labels.length ? series.labels : ['暂无']} series={[{ key: 'views', label: '播放量', color: '#257de0', values: series.views.length ? series.views : [null] }]} /></div><div><h3>完成率（%）</h3><TrendChart title="完成率趋势" labels={series.labels.length ? series.labels : ['暂无']} series={[{ key: 'completion', label: '完成率（%）', color: '#f47230', values: series.completion.length ? series.completion : [null] }]} /></div></div></Panel><Panel title="数据说明"><Info size={18} color="var(--moss)" /><p className="stat-note" style={{ lineHeight: 1.7, marginTop: 10 }}>指标直接来自 publication 与 metrics。缺失字段保持为“—”，不会将未知值转换为 0。</p><p className="stat-note" style={{ lineHeight: 1.7 }}>当前共 {publications.length} 条发布记录。指标窗口和录入时间由后端保存。</p></Panel></div></>}</div>;
}
