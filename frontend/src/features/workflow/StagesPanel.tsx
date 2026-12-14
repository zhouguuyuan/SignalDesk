import { SlidersHorizontal } from 'lucide-react';
import { Panel } from '@/components/ui';
import { stageLabels } from './config';
import type { WorkflowEditor } from './use-workflow';
import styles from './feature.module.css';

export function StagesPanel({ editor }: { editor: WorkflowEditor }) {
  const { config, editable, toggleStage } = editor;
  return <Panel title="Stage controls" action={<SlidersHorizontal size={15} color="var(--muted)" />}>
    <details className={styles['workflow-section-details']}>
      <summary className={styles['workflow-section-summary']}>Show stage enablement settings</summary>
      <div className={styles['stage-grid']}>
        {stageLabels.map(([stage, label]) => <label className={`${styles['stage-toggle']} ${config.stages[stage] ? styles['is-on'] : ''}`} key={stage}>
          <input type="checkbox" checked={config.stages[stage]} onChange={() => toggleStage(stage)} disabled={!editable} /><span>{label}</span>
        </label>)}
      </div>
      <p className="stat-note">Installing the video plugin enables slides, previews, and video stages. Uninstalling retains existing artifacts.</p>
    </details>
  </Panel>;
}
