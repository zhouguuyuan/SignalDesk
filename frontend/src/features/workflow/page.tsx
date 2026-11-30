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
  if (loading) return <div className="page"><LoadingBlock label="正在读取工作流…" /></div>;
  if (error || !config || !graph || !catalog) return <div className="page"><ErrorState message={error || '服务端尚未提供完整工作流配置。'} onRetry={load} /></div>;
  const editor: WorkflowEditor = { ...state, config, graph, catalog };
  return <div className="page">
    <header className="page-header"><div><p className="eyebrow">工作流 / Pipeline</p><h1>{workflowConfig.title}</h1><p className="lede">{workflowConfig.description}</p></div><div className="header-actions"><Button variant="secondary" disabled={saving || sourceBusy} onClick={load}><Settings2 size={14} />刷新</Button>{isAdmin && <Button loading={saving} disabled={sourceBusy} onClick={save}><Save size={14} />保存配置</Button>}</div></header>
    {!isAdmin && <div className={styles['workflow-readonly']} role="status"><CircleHelp size={16} />当前账号为只读成员，只有管理员可以修改供应商、密钥与阶段开关。</div>}
    {notice && <div className={styles['workflow-notice']} role="status"><CheckCircle2 size={15} />{notice}</div>}
    {!initialized && <div className={styles['workflow-callout']}><KeyRound size={18} /><div><strong>首次使用：先配置模型连接</strong><p>保存默认供应商和预算后，工作流节点会从“配置阻塞”进入可运行状态。密钥只在本次表单提交时发送，不会保存到浏览器。</p></div></div>}
    <div className={styles['workflow-layout']}>
      <div className={styles['workflow-main']}><Panel title="工作流链路" action={<span className="provider-state">版本 {config.revision}</span>}><WorkflowGraph graph={graph} onSelect={setSelected} /><p className={styles['workflow-hint']}>点击节点查看说明。状态同时使用图标和文字表达，不依赖颜色。</p></Panel>{selected && <Panel title={selected.label} action={<button className="icon-button" onClick={() => setSelected(null)} aria-label="关闭节点说明">×</button>}><p className="stat-note">{selected.reason || `${selected.label}由服务端按固定依赖调度。`}</p><div className={styles['workflow-node-detail']}><span>当前状态</span><strong>{selected.status}</strong><span>是否启用</span><strong>{selected.enabled ? '是' : '否'}</strong></div></Panel>}</div>
      <aside className={styles['workflow-side']}><ProviderPanel editor={editor} /><AdvancedRoutesPanel editor={editor} /><OutputPanels editor={editor} /><TopicSourcesPanel editor={editor} /><StagesPanel editor={editor} /></aside>
    </div>
  </div>;
}
