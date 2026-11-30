import { Panel } from '@/components/ui';
import type { WorkflowEditor } from './use-workflow';
import styles from './feature.module.css';

export function AdvancedRoutesPanel({ editor }: { editor: WorkflowEditor }) {
  const { config, secrets, secretInputs, editable, updateAdvancedRoute, updateSecret } = editor;
  return <Panel title="高级路由">
    <details className={styles['advanced-settings']}>
      <summary>展开信息处理 / 内容生产独立路由</summary>
      <p className="stat-note">默认路由复用一份密钥；仅在这里覆盖 URL、模型、密钥引用或价格时才会独立发送。</p>
      <div className={styles['advanced-route-list']}>
        {(['intelligence', 'production'] as const).map(name => {
          const route = config.routes[name] || {};
          const keyRef = route.key_ref || name;
          return <div className={styles['advanced-route']} key={name}>
            <div className={styles['advanced-route-title']}>
              <strong>{name === 'intelligence' ? '信息处理' : '内容生产'}</strong>
              <span className="provider-state">key_ref：{keyRef} {secrets[keyRef] ? '· 已配置' : '· 未配置'}</span>
            </div>
            <label className="form-label">Base URL<input className="text-input" value={route.base_url || ''} onChange={event => updateAdvancedRoute(name, { base_url: event.target.value })} disabled={!editable} placeholder="留空使用供应商默认地址" /></label>
            <label className="form-label">Model<input className="text-input" value={route.model || ''} onChange={event => updateAdvancedRoute(name, { model: event.target.value })} disabled={!editable} /></label>
            <label className="form-label">密钥引用<input className="text-input" value={keyRef} onChange={event => updateAdvancedRoute(name, { key_ref: event.target.value || name })} disabled={!editable} /></label>
            <label className="form-label">独立 API 密钥<input className="text-input" type="password" value={secretInputs[keyRef] || ''} onChange={event => {
              updateAdvancedRoute(name, { key_ref: keyRef }); updateSecret(keyRef, event.target.value);
            }} disabled={!editable} placeholder={secrets[keyRef] ? '留空保留现有密钥' : '可选，默认复用 default'} autoComplete="new-password" /></label>
            <div className={styles['price-grid']}>
              <label className="form-label">输入价格<input className="text-input" type="number" min="0" step="0.000001" value={route.input_price ?? ''} onChange={event => updateAdvancedRoute(name, { input_price: event.target.value === '' ? null : Number(event.target.value) })} disabled={!editable} /></label>
              <label className="form-label">输出价格<input className="text-input" type="number" min="0" step="0.000001" value={route.output_price ?? ''} onChange={event => updateAdvancedRoute(name, { output_price: event.target.value === '' ? null : Number(event.target.value) })} disabled={!editable} /></label>
            </div>
          </div>;
        })}
      </div>
    </details>
  </Panel>;
}
