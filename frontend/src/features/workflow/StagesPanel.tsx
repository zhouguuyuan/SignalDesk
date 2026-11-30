import { SlidersHorizontal } from 'lucide-react';
import { Panel } from '@/components/ui';
import { stageLabels } from './config';
import type { WorkflowEditor } from './use-workflow';
import styles from './feature.module.css';

export function StagesPanel({ editor }: { editor: WorkflowEditor }) {
  const { config, editable, toggleStage } = editor;
  return <Panel title="阶段开关" action={<SlidersHorizontal size={15} color="var(--muted)" />}>
    <details className={styles['workflow-section-details']}>
      <summary className={styles['workflow-section-summary']}>展开阶段启停设置</summary>
      <div className={styles['stage-grid']}>
        {stageLabels.map(([stage, label]) => <label className={`${styles['stage-toggle']} ${config.stages[stage] ? styles['is-on'] : ''}`} key={stage}>
          <input type="checkbox" checked={config.stages[stage]} onChange={() => toggleStage(stage)} disabled={!editable} /><span>{label}</span>
        </label>)}
      </div>
      <p className="stat-note">安装视频插件后会自动启用 PPT、预览和视频阶段；卸载不会删除旧工件。</p>
    </details>
  </Panel>;
}
