'use client';

import { useCallback, useEffect, useState } from 'react';
import { Blocks, CheckCircle2, Download, PackageCheck, ShieldCheck, Trash2 } from 'lucide-react';
import { api, ApiError } from '@/lib/api';
import type { PluginItem, User } from '@/lib/types';
import { Button, ErrorState, LoadingBlock, Panel } from '@/components/ui';

export default function PluginsPage() {
  const [plugins, setPlugins] = useState<PluginItem[]>([]);
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState('');
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const isAdmin = user?.role === 'admin';
  const load = useCallback(async () => {
    try { const [data, me] = await Promise.all([api.plugins(), api.me()]); setPlugins(data.items || []); setUser(me); setError(''); }
    catch (err) { setError(err instanceof ApiError ? err.message : '读取插件市场失败。'); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { load(); }, [load]);
  async function changePlugin(plugin: PluginItem) {
    setBusy(plugin.id); setNotice('');
    try { const data = plugin.installed ? await api.uninstallPlugin(plugin.id) : await api.installPlugin(plugin.id); setPlugins(data.items || []); setNotice(plugin.installed ? `已卸载 ${plugin.name}。旧工件仍会保留。` : `已安装 ${plugin.name}，工作流已更新。`); }
    catch (err) { setNotice(err instanceof ApiError ? err.message : '插件操作失败。'); }
    finally { setBusy(''); }
  }
  if (loading) return <div className="page"><LoadingBlock label="正在读取插件市场…" /></div>;
  if (error) return <div className="page"><ErrorState message={error} onRetry={load} /></div>;
  return <div className="page plugins-page"><header className="page-header"><div><p className="eyebrow">扩展 / Plugins</p><h1>插件市场</h1><p className="lede">只展示随 SignalDesk 发布、经过验证的内置插件。这里不会下载任意远程代码。</p></div><Button variant="secondary" onClick={load}><Blocks size={15} />刷新市场</Button></header>{!isAdmin && <div className="workflow-readonly" role="status"><ShieldCheck size={16} />你可以查看插件能力与要求；安装和卸载仅限管理员。</div>}{notice && <div className="workflow-notice" role="status"><CheckCircle2 size={15} />{notice}</div>}<Panel title="可用插件" action={<span className="provider-state">{plugins.length} 个内置插件</span>}><div className="plugin-grid">{plugins.map(plugin => <article className="plugin-card" key={plugin.id}><div className="plugin-card-head"><span className="plugin-icon"><Blocks size={21} /></span><span className="plugin-title"><strong>{plugin.name}</strong><small>{plugin.id} · v{plugin.version}</small></span>{plugin.installed ? <span className="plugin-installed"><PackageCheck size={14} />已安装</span> : <span className="plugin-bundled">内置</span>}</div><p>{plugin.description}</p><div className="plugin-meta"><span>能力：{plugin.capabilities.join('、') || '—'}</span><span>许可证：{plugin.license}</span>{plugin.requirements.length > 0 && <span>要求：{plugin.requirements.join('、')}</span>}</div><div className="plugin-card-foot"><span className="provider-state"><ShieldCheck size={12} />服务端内置清单</span>{isAdmin && <Button variant={plugin.installed ? 'danger' : 'primary'} loading={busy === plugin.id} onClick={() => changePlugin(plugin)}>{plugin.installed ? <><Trash2 size={14} />卸载插件</> : <><Download size={14} />安装插件</>}</Button>}</div></article>)}</div>{plugins.length === 0 && <div className="empty-state"><Blocks className="empty-icon" size={24} /><h3>暂无内置插件</h3><p>插件由服务端随版本发布，不支持从网络安装。</p></div>}</Panel></div>;
}
