import { FlaskConical } from 'lucide-react';
import { Button, Panel } from '@/components/ui';
import type { WorkflowEditor } from './use-workflow';
import styles from './feature.module.css';

export function ProviderPanel({ editor }: { editor: WorkflowEditor }) {
  const { config, secrets, presets, presetChoice, secretInputs, testing, editable, currentRoute,
    updateConfig, updateRoute, updateSecret, testConnection, selectPreset } = editor;
  const keyRef = currentRoute.key_ref || 'default';
  return <Panel title="模型连接">
    <label className="form-label" htmlFor="provider-preset">供应商预设</label>
    <select id="provider-preset" className={`select-input ${styles['workflow-full-input']}`} value={presetChoice} onChange={event => selectPreset(event.target.value)} disabled={!editable}>
      {presets.filter(preset => preset.id !== 'custom').map(preset => <option value={preset.id} key={preset.id}>{preset.name}</option>)}
      {!presets.length && <option value="deepseek">DeepSeek（默认）</option>}
      <option value="custom">自定义供应商</option>
    </select>
    <div className="form-group">
      <label className="form-label" htmlFor="model-name">模型名称</label>
      <input id="model-name" className="text-input" value={currentRoute.model || ''} onChange={event => updateRoute({ model: event.target.value })} disabled={!editable} placeholder="例如 deepseek-flash" />
    </div>
    <div className="form-group">
      <label className="form-label" htmlFor="base-url">默认 Base URL</label>
      <input id="base-url" className="text-input" type="url" value={currentRoute.base_url || ''} onChange={event => updateRoute({ base_url: event.target.value })} disabled={!editable} placeholder="https://api.example.com/v1" />
    </div>
    <div className={styles['price-grid']}>
      <label className="form-label">输入价格<input className="text-input" type="number" min="0" step="0.000001" value={currentRoute.input_price ?? ''} onChange={event => updateRoute({ input_price: event.target.value === '' ? null : Number(event.target.value) })} disabled={!editable} /></label>
      <label className="form-label">输出价格<input className="text-input" type="number" min="0" step="0.000001" value={currentRoute.output_price ?? ''} onChange={event => updateRoute({ output_price: event.target.value === '' ? null : Number(event.target.value) })} disabled={!editable} /></label>
    </div>
    <div className="form-group">
      <label className="form-label" htmlFor="secret-key">API 密钥 <span className={secrets[keyRef] ? styles['secret-state'] : 'provider-state'}>{secrets[keyRef] ? '已配置' : '未配置'}</span></label>
      <input id="secret-key" className="text-input" type="password" value={secretInputs[keyRef] || ''} onChange={event => updateSecret(keyRef, event.target.value)} disabled={!editable} placeholder={secrets[keyRef] ? '留空表示保留现有密钥' : '输入密钥后保存'} autoComplete="new-password" />
    </div>
    <div className={styles['connection-actions']}>
      <Button variant="secondary" loading={testing === 'research'} disabled={!editor.isAdmin || editor.saving || Boolean(testing)} onClick={() => testConnection('research')}><FlaskConical size={14} />测试研究</Button>
      <Button variant="secondary" loading={testing === 'content_plan'} disabled={!editor.isAdmin || editor.saving || Boolean(testing)} onClick={() => testConnection('content_plan')}><FlaskConical size={14} />测试计划</Button>
    </div>
    <div className={styles['budget-controls']}>
      <label className="form-label">每日预算（USD）<input className="text-input" type="number" min="0.01" step="0.01" value={config.daily_budget_usd ?? ''} onChange={event => updateConfig({ daily_budget_usd: event.target.value === '' ? null : Number(event.target.value) })} disabled={!editable} /></label>
      <label className={styles['source-check']}><input type="checkbox" checked={config.billing_consent} onChange={event => updateConfig({ billing_consent: event.target.checked })} disabled={!editable} />确认允许使用此预算调用计费模型</label>
    </div>
  </Panel>;
}
