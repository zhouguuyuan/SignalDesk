'use client';

import { CheckCircle2, CircleHelp, KeyRound, Save, Settings2 } from 'lucide-react';
import { WorkflowGraph } from '@/components/workflow-graph';
import { Button, ErrorState, LoadingBlock, Panel } from '@/components/ui';
import { workflowConfig } from './config';
import { useWorkflow, type WorkflowEditor } from './use-workflow';
import { ProviderPanel } from './ProviderPanel';
import { AdvancedRoutesPanel } from './AdvancedRoutesPanel';
import { OutputPanels } from './OutputPanels';
import { TopicSourcesPanel } from './TopicSourcesPanel';
import { StagesPanel } from './StagesPanel';
import styles from './feature.module.css';

export default function WorkflowPage() {
  const state = useWorkflow();
  const { config, graph, catalog, selected, loading, error, notice, isAdmin, saving, sourceBusy, initialized, load, save, setSelected } = state;
  if (loading) return <div className="page"><LoadingBlock label="Loading workflow…" /></div>;
  if (error || !config || !graph || !catalog) return <div className="page"><ErrorState message={error || 'The server has not provided complete workflow configuration.'} onRetry={load} /></div>;
  const editor: WorkflowEditor = { ...state, config, graph, catalog };
  return <div className="page">
    <header className="page-header"><div><p className="eyebrow">Workflow / Pipeline</p><h1>{workflowConfig.title}</h1><p className="lede">{workflowConfig.description}</p></div><div className="header-actions"><Button variant="secondary" disabled={saving || sourceBusy} onClick={load}><Settings2 size={14} />Refresh</Button>{isAdmin && <Button loading={saving} disabled={sourceBusy} onClick={save}><Save size={14} />Save configuration</Button>}</div></header>
    {!isAdmin && <div className={styles['workflow-readonly']} role="status"><CircleHelp size={16} />This account has read-only access. Only administrators can change providers, keys, and stage controls.</div>}
    {notice && <div className={styles['workflow-notice']} role="status"><CheckCircle2 size={15} />{notice}</div>}
    {!initialized && <div className={styles['workflow-callout']}><KeyRound size={18} /><div><strong>First run: configure a model connection</strong><p>Save the default provider and budget to make configured workflow stages runnable. Keys are sent only with this form submission and are never stored in the browser.</p></div></div>}
    <div className={styles['workflow-layout']}>
      <div className={styles['workflow-main']}><Panel title="Workflow pipeline" action={<span className="provider-state">Version {config.revision}</span>}><WorkflowGraph graph={graph} onSelect={setSelected} /><p className={styles['workflow-hint']}>Select a node for details. Status uses both icons and text, not color alone.</p></Panel>{selected && <Panel title={selected.label} action={<button className="icon-button" onClick={() => setSelected(null)} aria-label="Close node details">×</button>}><p className="stat-note">{selected.reason || `${selected.label} is scheduled by the server using fixed dependencies.`}</p><div className={styles['workflow-node-detail']}><span>Current status</span><strong>{selected.status}</strong><span>Enabled</span><strong>{selected.enabled ? 'Yes' : 'No'}</strong></div></Panel>}</div>
      <aside className={styles['workflow-side']}><ProviderPanel editor={editor} /><AdvancedRoutesPanel editor={editor} /><OutputPanels editor={editor} /><TopicSourcesPanel editor={editor} /><StagesPanel editor={editor} /></aside>
    </div>
  </div>;
}
