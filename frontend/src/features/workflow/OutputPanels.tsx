import Link from 'next/link';
import { ExternalLink } from 'lucide-react';
import { Panel } from '@/components/ui';
import type { WorkflowEditor } from './use-workflow';
import styles from './feature.module.css';

export function OutputPanels({ editor }: { editor: WorkflowEditor }) {
  const { config, adapters, editable, updatePrompt, updatePlugin } = editor;
  return <>
    <Panel title="Extensions">
      <p className="stat-note">Only trusted, server-registered adapters are shown. Secrets, commands, and remote download details are never echoed back.</p>
      <div className={styles['workflow-plugin-groups']}>
        <div className={styles['workflow-plugin-group']}>
          <strong>Built-in capabilities</strong>
          <div className={styles['plugin-select-grid']}>
            {(['ppt', 'narration', 'tts'] as const).map(kind => <label className="form-label" key={kind}>
              {kind === 'ppt' ? 'Slide plugin' : kind === 'narration' ? 'Narration plugin' : 'TTS plugin'}
              <select className="select-input" value={config.plugins[kind] || (kind === 'tts' ? 'none' : 'builtin')} onChange={event => updatePlugin(kind, event.target.value)} disabled={!editable}>
                <option value={kind === 'tts' ? 'none' : 'builtin'}>{kind === 'ppt' ? 'Built-in slides' : kind === 'narration' ? 'Built-in narration' : 'No TTS'}</option>
                {adapters.filter(adapter => adapter.capabilities.includes(kind)).map(adapter => <option value={adapter.id} key={adapter.id}>{adapter.name} · v{adapter.version}</option>)}
              </select>
            </label>)}
          </div>
        </div>
        <div className={styles['workflow-plugin-source']}>
          <span className="provider-state">Extension sources</span><span className="stat-note">Adapters come from the trusted manifest registered on the server.</span>
          <Link className="button button-ghost" href="/plugins"><ExternalLink size={14} />Manage extensions</Link>
        </div>
      </div>
    </Panel>
    <Panel title="Rendering prompts">
      <details className={styles['workflow-section-details']}>
        <summary className={styles['workflow-section-summary']}>Show stage-specific style prompts</summary>
        <p className="stat-note">These additional prompts guide each stage. They do not replace factual sources.</p>
        {(['research', 'content_plan', 'narration'] as const).map(name => <label className="form-label" key={name}>
          {name === 'research' ? 'Research style' : name === 'content_plan' ? 'Content planning style' : 'Narration style'}
          <textarea className={`textarea ${styles['compact-textarea']}`} value={config.prompts[name] || ''} onChange={event => updatePrompt(name, event.target.value)} disabled={!editable} placeholder="Optional: describe tone, structure, or audience" />
        </label>)}
      </details>
    </Panel>
  </>;
}
