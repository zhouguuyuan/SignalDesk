'use client';

import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import { Bell, ExternalLink } from 'lucide-react';
import { api, ApiError } from '@/lib/api';
import { EmptyState, ErrorState, LoadingBlock, Panel } from '@/components/ui';

export default function NotificationsPage() {
  const [webUrl, setWebUrl] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const load = useCallback(async () => {
    try {
      const settings = await api.settings();
      setWebUrl(settings.providers?.ntfy?.web_url || '');
      setError('');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '读取通知设置失败。');
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => { load(); }, [load]);
  if (loading) return <div className="page"><LoadingBlock /></div>;
  if (error) return <div className="page"><ErrorState message={error} onRetry={load} /></div>;

  return <div className="page">
    <header className="page-header"><div><p className="eyebrow">工作台 / 通知</p><h1>团队通知</h1><p className="lede">每 150 分钟发现新候选。通知只引导查看，确认制作并认领后才会启动研究和素材生产。</p></div></header>
    <Panel title="仅密钥通知中心" action={<Bell size={18} />}>
      {webUrl ? <><p>通知中心与工作台分别使用团队密钥登录，不需要用户名。进入后订阅 <strong>signaldesk</strong>，在设置中启用“后台通知 / Background notifications”。</p><a className="button button-primary" href={webUrl} target="_blank" rel="noreferrer">打开通知中心 <ExternalLink size={15} /></a></> : <EmptyState title="通知网页地址未配置" body="请管理员设置非秘密的 SIGNALDESK_NTFY_PUBLIC_URL；不要把程序发布 token 或内网地址填写到浏览器。" />}
    </Panel>
    <Panel title="Android 手机">
      <ol><li>使用 Chrome 等支持 Web Push 的浏览器打开通知中心，输入团队密钥。</li><li>订阅 signaldesk，启用后台通知，并在系统弹窗中允许通知。可通过浏览器菜单“安装应用”或“添加到主屏幕”。</li><li>确认系统没有禁用此站点/应用的通知，关闭页面后用明确标注的验收通知测试锁屏送达。</li></ol>
    </Panel>
    <Panel title="iPhone / iPad">
      <ol><li>需要 iOS/iPadOS 16.4 或更新版本。用 Safari 打开通知中心，通过分享菜单“添加到主屏幕”。</li><li>从主屏幕图标打开 PWA；如提示登录，再输入团队密钥。订阅 signaldesk，在 PWA 内开启后台通知并允许系统通知。</li><li>普通 Safari 标签页不作为后台推送保证。锁屏后测试真实通知，并检查专注模式、通知权限和网络。</li></ol>
    </Panel>
    <Panel title="权限与送达边界">
      <p>后台推送通过浏览器厂商中转，通知内容加密；HTTP 提交成功不等于手机已收到。浏览器权限由每台设备单独授权，工作台不能远程替你开启。</p>
      <p>网页退出或会话到期不会自动撤销已经建立的设备推送订阅。停用此设备前，请在通知中心关闭后台通知或取消订阅；必要时在系统设置中撤销该站点通知权限。会话过期后读取消息或续订需重新输入密钥，长期不打开应用的订阅也可能过期。</p>
      <p>免费采集、去重评分和候选推送自动运行；研究、分镜和三时长横竖 PPT 在人工认领后生成。素材由团队核查并人工发布。</p>
      <Link className="button button-secondary" href="/production">查看生产进度</Link>
    </Panel>
  </div>;
}
