import { Panel } from '@/components/ui';
import type { WorkflowEditor } from './use-workflow';
import styles from './feature.module.css';

export function AdvancedRoutesPanel({ editor }: { editor: WorkflowEditor }) {
  const { config, secrets, secretInputs, editable, updateAdvancedRoute, updateSecret } = editor;
  return <Panel title="Advanced routing">
    <details className={styles['advanced-settings']}>
      <summary>Show separate intelligence / production routes</summary>
      <p className="stat-note">The default routes share one key. A route is sent separately only when its URL, model, key reference, or pricing is overridden here.</p>
      <div className={styles['advanced-route-list']}>
        {(['intelligence', 'production'] as const).map(name => {
          const route = config.routes[name] || {};
          const keyRef = route.key_ref || name;
          return <div className={styles['advanced-route']} key={name}>
            <div className={styles['advanced-route-title']}>
              <strong>{name === 'intelligence' ? 'Intelligence' : 'Production'}</strong>
              <span className="provider-state">key_ref:{keyRef} {secrets[keyRef] ? '· Configured' : '· Not configured'}</span>
            </div>
            <label className="form-label">Base URL<input className="text-input" value={route.base_url || ''} onChange={event => updateAdvancedRoute(name, { base_url: event.target.value })} disabled={!editable} placeholder="Leave blank to use the default provider URL" /></label>
            <label className="form-label">Model<input className="text-input" value={route.model || ''} onChange={event => updateAdvancedRoute(name, { model: event.target.value })} disabled={!editable} /></label>
            <label className="form-label">Key reference<input className="text-input" value={keyRef} onChange={event => updateAdvancedRoute(name, { key_ref: event.target.value || name })} disabled={!editable} /></label>
            <label className="form-label">Separate API key<input className="text-input" type="password" value={secretInputs[keyRef] || ''} onChange={event => {
              updateAdvancedRoute(name, { key_ref: keyRef }); updateSecret(keyRef, event.target.value);
            }} disabled={!editable} placeholder={secrets[keyRef] ? 'Leave blank to keep the existing key' : 'Optional; shares default unless overridden'} autoComplete="new-password" /></label>
            <div className={styles['price-grid']}>
              <label className="form-label">Input price<input className="text-input" type="number" min="0" step="0.000001" value={route.input_price ?? ''} onChange={event => updateAdvancedRoute(name, { input_price: event.target.value === '' ? null : Number(event.target.value) })} disabled={!editable} /></label>
              <label className="form-label">Output price<input className="text-input" type="number" min="0" step="0.000001" value={route.output_price ?? ''} onChange={event => updateAdvancedRoute(name, { output_price: event.target.value === '' ? null : Number(event.target.value) })} disabled={!editable} /></label>
            </div>
          </div>;
        })}
      </div>
    </details>
  </Panel>;
}
