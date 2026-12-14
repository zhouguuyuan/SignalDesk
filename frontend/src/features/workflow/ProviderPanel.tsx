import { FlaskConical } from 'lucide-react';
import { Button, Panel } from '@/components/ui';
import type { WorkflowEditor } from './use-workflow';
import styles from './feature.module.css';

export function ProviderPanel({ editor }: { editor: WorkflowEditor }) {
  const { config, secrets, presets, presetChoice, secretInputs, testing, editable, currentRoute,
    updateConfig, updateRoute, updateSecret, testConnection, selectPreset } = editor;
  const keyRef = currentRoute.key_ref || 'default';
  return <Panel title="Model connection">
    <label className="form-label" htmlFor="provider-preset">Provider preset</label>
    <select id="provider-preset" className={`select-input ${styles['workflow-full-input']}`} value={presetChoice} onChange={event => selectPreset(event.target.value)} disabled={!editable}>
      {presets.filter(preset => preset.id !== 'custom').map(preset => <option value={preset.id} key={preset.id}>{preset.name}</option>)}
      {!presets.length && <option value="deepseek">DeepSeek (default)</option>}
      <option value="custom">Custom provider</option>
    </select>
    <div className="form-group">
      <label className="form-label" htmlFor="model-name">Model name</label>
      <input id="model-name" className="text-input" value={currentRoute.model || ''} onChange={event => updateRoute({ model: event.target.value })} disabled={!editable} placeholder="For example, deepseek-flash" />
    </div>
    <div className="form-group">
      <label className="form-label" htmlFor="base-url">Default base URL</label>
      <input id="base-url" className="text-input" type="url" value={currentRoute.base_url || ''} onChange={event => updateRoute({ base_url: event.target.value })} disabled={!editable} placeholder="https://api.example.com/v1" />
    </div>
    <div className={styles['price-grid']}>
      <label className="form-label">Input price<input className="text-input" type="number" min="0" step="0.000001" value={currentRoute.input_price ?? ''} onChange={event => updateRoute({ input_price: event.target.value === '' ? null : Number(event.target.value) })} disabled={!editable} /></label>
      <label className="form-label">Output price<input className="text-input" type="number" min="0" step="0.000001" value={currentRoute.output_price ?? ''} onChange={event => updateRoute({ output_price: event.target.value === '' ? null : Number(event.target.value) })} disabled={!editable} /></label>
    </div>
    <div className="form-group">
      <label className="form-label" htmlFor="secret-key">API key <span className={secrets[keyRef] ? styles['secret-state'] : 'provider-state'}>{secrets[keyRef] ? 'Configured' : 'Not configured'}</span></label>
      <input id="secret-key" className="text-input" type="password" value={secretInputs[keyRef] || ''} onChange={event => updateSecret(keyRef, event.target.value)} disabled={!editable} placeholder={secrets[keyRef] ? 'Leave blank to keep the existing key' : 'Enter a key, then save'} autoComplete="new-password" />
    </div>
    <div className={styles['connection-actions']}>
      <Button variant="secondary" loading={testing === 'research'} disabled={!editor.isAdmin || editor.saving || Boolean(testing)} onClick={() => testConnection('research')}><FlaskConical size={14} />Test research</Button>
      <Button variant="secondary" loading={testing === 'content_plan'} disabled={!editor.isAdmin || editor.saving || Boolean(testing)} onClick={() => testConnection('content_plan')}><FlaskConical size={14} />Test planning</Button>
    </div>
    <div className={styles['budget-controls']}>
      <label className="form-label">Daily budget (USD)<input className="text-input" type="number" min="0.01" step="0.01" value={config.daily_budget_usd ?? ''} onChange={event => updateConfig({ daily_budget_usd: event.target.value === '' ? null : Number(event.target.value) })} disabled={!editable} /></label>
      <label className={styles['source-check']}><input type="checkbox" checked={config.billing_consent} onChange={event => updateConfig({ billing_consent: event.target.checked })} disabled={!editable} />Authorize billable model calls within this budget</label>
    </div>
  </Panel>;
}
