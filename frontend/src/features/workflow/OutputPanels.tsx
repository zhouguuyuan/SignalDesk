import Link from 'next/link';
import { ExternalLink } from 'lucide-react';
import { Panel } from '@/components/ui';
import type { WorkflowEditor } from './use-workflow';
import styles from './feature.module.css';

export function OutputPanels({ editor }: { editor: WorkflowEditor }) {
  const { config, adapters, editable, updatePrompt, updatePlugin } = editor;
  return <>
    <Panel title="扩展插件">
      <p className="stat-note">只显示服务端可信登记的扩展适配器；秘密、命令和远程下载信息不会回显。</p>
      <div className={styles['workflow-plugin-groups']}>
        <div className={styles['workflow-plugin-group']}>
          <strong>内置能力</strong>
          <div className={styles['plugin-select-grid']}>
            {(['ppt', 'narration', 'tts'] as const).map(kind => <label className="form-label" key={kind}>
              {kind === 'ppt' ? 'PPT 插件' : kind === 'narration' ? '口播插件' : 'TTS 插件'}
              <select className="select-input" value={config.plugins[kind] || (kind === 'tts' ? 'none' : 'builtin')} onChange={event => updatePlugin(kind, event.target.value)} disabled={!editable}>
                <option value={kind === 'tts' ? 'none' : 'builtin'}>{kind === 'ppt' ? '内置 PPT' : kind === 'narration' ? '内置口播' : '不使用 TTS'}</option>
                {adapters.filter(adapter => adapter.capabilities.includes(kind)).map(adapter => <option value={adapter.id} key={adapter.id}>{adapter.name} · v{adapter.version}</option>)}
              </select>
            </label>)}
          </div>
        </div>
        <div className={styles['workflow-plugin-source']}>
          <span className="provider-state">扩展来源</span><span className="stat-note">适配器来自服务端登记的安全清单。</span>
          <Link className="button button-ghost" href="/plugins"><ExternalLink size={14} />管理扩展插件</Link>
        </div>
      </div>
    </Panel>
    <Panel title="渲染提示词">
      <details className={styles['workflow-section-details']}>
        <summary className={styles['workflow-section-summary']}>展开阶段风格提示词</summary>
        <p className="stat-note">这些附加提示词会传给对应阶段，不能替代事实来源。</p>
        {(['research', 'content_plan', 'narration'] as const).map(name => <label className="form-label" key={name}>
          {name === 'research' ? '研究风格' : name === 'content_plan' ? '内容计划风格' : '口播风格'}
          <textarea className={`textarea ${styles['compact-textarea']}`} value={config.prompts[name] || ''} onChange={event => updatePrompt(name, event.target.value)} disabled={!editable} placeholder="可选，描述语气、结构或受众" />
        </label>)}
      </details>
    </Panel>
  </>;
}
