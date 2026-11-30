'use client';

import { CheckCircle2, CircleDashed, CircleX, Clock3, GitBranch, LoaderCircle, LockKeyhole, SkipForward } from 'lucide-react';
import type { PipelineGraph, PipelineGraphNode } from '@/lib/types';
import { cn } from './utils';

const statusMeta: Record<string, { label: string; icon: typeof CheckCircle2 }> = {
  pending: { label: '等待执行', icon: CircleDashed },
  configured: { label: '已配置', icon: CheckCircle2 },
  blocked: { label: '配置阻塞', icon: LockKeyhole },
  queued: { label: '排队中', icon: Clock3 },
  running: { label: '执行中', icon: LoaderCircle },
  failed: { label: '失败', icon: CircleX },
  succeeded: { label: '已完成', icon: CheckCircle2 },
  skipped: { label: '已跳过', icon: SkipForward },
};

function NodeCard({ node, onSelect }: { node: PipelineGraphNode; onSelect?: (node: PipelineGraphNode) => void }) {
  const meta = statusMeta[node.status] || statusMeta.pending;
  const Icon = meta.icon;
  return <button type="button" className={cn('workflow-node', !node.enabled && 'is-disabled')} onClick={() => onSelect?.(node)} aria-label={`${node.label}，${meta.label}`}>
    <span className="workflow-node-icon" aria-hidden><GitBranch size={16} /></span>
    <span className="workflow-node-copy"><strong>{node.label}</strong><small>{node.reason || (node.optional ? '可选阶段' : '固定阶段')}</small></span>
    <span className={cn('workflow-status', node.status === 'running' && 'is-running')}><Icon size={14} /><span>{meta.label}</span></span>
  </button>;
}

export function WorkflowGraph({ graph, onSelect }: { graph: PipelineGraph; onSelect?: (node: PipelineGraphNode) => void }) {
  const byId = new Map(graph.nodes.map(node => [node.id, node]));
  const preferredLevels = [['collect'], ['filter'], ['research'], ['plan'], ['ppt', 'narration'], ['export'], ['video']];
  const used = new Set<string>();
  const levels = preferredLevels.map(ids => ids.map(id => byId.get(id)).filter((node): node is PipelineGraphNode => Boolean(node))).filter(level => level.length);
  graph.nodes.filter(node => !used.has(node.id)).forEach(node => { if (!levels.some(level => level.some(item => item.id === node.id))) levels.push([node]); });
  levels.forEach(level => level.forEach(node => used.add(node.id)));
  return <div className={cn('workflow-graph', byId.has('video') && 'has-video')} role="list" aria-label="固定工作流链路">
    {levels.map((level, index) => <div className="workflow-level-wrap" key={level.map(node => node.id).join('-')}>
      <div className={cn('workflow-level', level.length > 1 && 'is-branch')} role="listitem">{level.map(node => <NodeCard key={node.id} node={node} onSelect={onSelect} />)}</div>
      {index < levels.length - 1 && <div className="workflow-edge" aria-hidden><span /></div>}
    </div>)}
  </div>;
}
