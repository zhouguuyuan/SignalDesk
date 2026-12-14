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
    catch (err) { setError(err instanceof ApiError ? err.message : 'Could not load extensions.'); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { load(); }, [load]);
  async function changePlugin(plugin: PluginItem) {
    setBusy(plugin.id); setNotice('');
    try { const data = plugin.installed ? await api.uninstallPlugin(plugin.id) : await api.installPlugin(plugin.id); setPlugins(data.items || []); setNotice(plugin.installed ? `Uninstalled ${plugin.name}. Existing artifacts are retained.` : `Installed ${plugin.name}; the workflow has been updated.`); }
    catch (err) { setNotice(err instanceof ApiError ? err.message : 'Could not update the plugin.'); }
    finally { setBusy(''); }
  }
  if (loading) return <div className="page"><LoadingBlock label="Loading extensions…" /></div>;
  if (error) return <div className="page"><ErrorState message={error} onRetry={load} /></div>;
  return <div className="page plugins-page"><header className="page-header"><div><p className="eyebrow">Extensions / Plugins</p><h1>Extensions</h1><p className="lede">Shows validated built-in plugins distributed with SignalDesk. Arbitrary remote code is never downloaded here.</p></div><Button variant="secondary" onClick={load}><Blocks size={15} />Refresh list</Button></header>{!isAdmin && <div className="workflow-readonly" role="status"><ShieldCheck size={16} />You can review plugin capabilities and requirements. Only administrators can install or uninstall plugins.</div>}{notice && <div className="workflow-notice" role="status"><CheckCircle2 size={15} />{notice}</div>}<Panel title="Available plugins" action={<span className="provider-state">{plugins.length} built-in plugins</span>}><div className="plugin-grid">{plugins.map(plugin => <article className="plugin-card" key={plugin.id}><div className="plugin-card-head"><span className="plugin-icon"><Blocks size={21} /></span><span className="plugin-title"><strong>{plugin.name}</strong><small>{plugin.id} · v{plugin.version}</small></span>{plugin.installed ? <span className="plugin-installed"><PackageCheck size={14} />Installed</span> : <span className="plugin-bundled">Built-in</span>}</div><p>{plugin.description}</p><div className="plugin-meta"><span>Capabilities: {plugin.capabilities.join(', ') || '—'}</span><span>License:{plugin.license}</span>{plugin.requirements.length > 0 && <span>Requirements: {plugin.requirements.join(', ')}</span>}</div><div className="plugin-card-foot"><span className="provider-state"><ShieldCheck size={12} />Built-in server manifest</span>{isAdmin && <Button variant={plugin.installed ? 'danger' : 'primary'} loading={busy === plugin.id} onClick={() => changePlugin(plugin)}>{plugin.installed ? <><Trash2 size={14} />Uninstall plugin</> : <><Download size={14} />Install plugin</>}</Button>}</div></article>)}</div>{plugins.length === 0 && <div className="empty-state"><Blocks className="empty-icon" size={24} /><h3>No built-in plugins</h3><p>Plugins are distributed with the server release; network installation is not supported.</p></div>}</Panel></div>;
}
