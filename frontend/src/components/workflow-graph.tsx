'use client';

import { CheckCircle2, CircleDashed, CircleX, Clock3, GitBranch, LoaderCircle, LockKeyhole, SkipForward } from 'lucide-react';
import type { PipelineGraph, PipelineGraphNode } from '@/lib/types';
import { cn } from './utils';

const statusMeta: Record<string, { label: string; icon: typeof CheckCircle2 }> = {
  pending: { label: 'Waiting', icon: CircleDashed },
  configured: { label: 'Configured', icon: CheckCircle2 },
  blocked: { label: 'Configuration required', icon: LockKeyhole },
  queued: { label: 'Queued', icon: Clock3 },
  running: { label: 'Running', icon: LoaderCircle },
  failed: { label: 'Failed', icon: CircleX },
  succeeded: { label: 'Completed', icon: CheckCircle2 },
  skipped: { label: 'Skipped', icon: SkipForward },
};

function NodeCard({ node, onSelect }: { node: PipelineGraphNode; onSelect?: (node: PipelineGraphNode) => void }) {
  const meta = statusMeta[node.status] || statusMeta.pending;
  const Icon = meta.icon;
  return <button type="button" className={cn('workflow-node', !node.enabled && 'is-disabled')} onClick={() => onSelect?.(node)} aria-label={`${node.label}, ${meta.label}`}>
    <span className="workflow-node-icon" aria-hidden><GitBranch size={16} /></span>
    <span className="workflow-node-copy"><strong>{node.label}</strong><small>{node.reason || (node.optional ? 'Optional stage' : 'Fixed stage')}</small></span>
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
  return <div className={cn('workflow-graph', byId.has('video') && 'has-video')} role="list" aria-label="Fixed workflow pipeline">
    {levels.map((level, index) => <div className="workflow-level-wrap" key={level.map(node => node.id).join('-')}>
      <div className={cn('workflow-level', level.length > 1 && 'is-branch')} role="listitem">{level.map(node => <NodeCard key={node.id} node={node} onSelect={onSelect} />)}</div>
      {index < levels.length - 1 && <div className="workflow-edge" aria-hidden><span /></div>}
    </div>)}
  </div>;
}
