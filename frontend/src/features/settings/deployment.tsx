'use client';
import {useEffect, useState} from 'react';
import {api} from '@/lib/api';
import type {DeploymentSnapshot} from '@/lib/deployment';
import {Button, ErrorState, LoadingBlock, Panel} from '@/components/ui';

export function Deployment(){
  const [data,setData]=useState<DeploymentSnapshot|null>(null),[error,setError]=useState(''),[notice,setNotice]=useState('');
  async function load(){setData(null);setError('');try{setData(await api.deployment());}catch(error){setError(error instanceof Error?error.message:'部署检查失败');}}
  useEffect(()=>{void load();},[]);
  return <Panel title="部署与系统" action={<Button variant="secondary" onClick={()=>void load()}>重新检查</Button>}>
    <p className="stat-note">管理员只读检查，不触发采集、迁移、模型调用或重启。版本信息缺失表示安装未提供包元数据，不据此猜测版本。</p>
    {error?<ErrorState message={error} onRetry={()=>void load()}/>:!data?<LoadingBlock/>:<>
      <dl>{[['运行 / 安装版本',`${data.running_version??'未知'} / ${data.installed_version??'未知'}`],['部署方式',data.mode],['数据库',data.database],['迁移版本',data.migration?.join(', ')??'未知'],['队列',data.queue?Object.entries(data.queue).map(([key,value])=>`${key}: ${value}`).join('；'):'未知'],['工件目录',data.storage.exists?'存在':'不存在或不可访问'],['磁盘可用',data.storage.disk?`${(data.storage.disk.free_bytes/1024**3).toFixed(1)} GiB`:'未知'],['Worker',data.worker.reason],['Scheduler',data.scheduler.reason],['备份',data.backup.reason]].map(([key,value])=><div key={key} style={{padding:'10px 0',borderBottom:'1px solid var(--border)'}}><dt>{key}</dt><dd style={{margin:'6px 0',overflowWrap:'anywhere'}}>{value}</dd></div>)}</dl>
      {!data.checks_complete&&<p role="alert">数据库、迁移或队列检查未全部完成；请在服务主机查看 API 日志，不要把部分可读当作服务整体就绪。</p>}
      <details><summary>维护命令示例（先替换实例路径）</summary><p>命令在服务主机执行；多实例须加启动时相同的 Compose project。备份前先停应用写入者，保留数据库。不要执行 down -v。</p>{Object.entries(data.commands).map(([key,command])=><div key={key}><h3>{({doctor:'部署预检',logs:'日志',backup:'离线备份'} as Record<string,string>)[key]??key}</h3><pre style={{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}}>{command}</pre><Button variant="secondary" onClick={async()=>{try{await navigator.clipboard.writeText(command);setNotice('命令示例已复制；需核对路径，未执行。');}catch{setNotice('复制失败，请手动选择命令。');}}}>复制示例</Button></div>)}</details>
      <p className="stat-note">采样时间：{data.observed_at}。健康检查不代表模型可用、输出已交付或备份能恢复。</p>
    </>}
    <p role="status">{notice}</p>
  </Panel>;
}
