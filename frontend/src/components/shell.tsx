'use client';

import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { BarChart3, Bell, BookOpen, Blocks, ChevronRight, Factory, GitBranch, LogOut, Radar, Settings, Signal, UserRound } from 'lucide-react';
import { useEffect, useState, type ReactNode } from 'react';
import { api } from '@/lib/api';
import type { User } from '@/lib/types';
import { Button } from './ui';
import { cn } from './utils';

const nav = [
  { href: '/radar', label: '趋势雷达', hint: '发现与排序', icon: Radar },
  { href: '/production', label: '生产看板', hint: '任务与交付', icon: Factory },
  { href: '/workflow', label: '工作流', hint: '采集到交付', icon: GitBranch },
  { href: '/plugins', label: '插件市场', hint: '内置扩展', icon: Blocks },
  { href: '/analytics', label: '效果分析', hint: '反馈与复盘', icon: BarChart3 },
  { href: '/settings', label: '设置', hint: '来源与策略', icon: Settings },
];

export function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const isLogin = pathname === '/login';

  useEffect(() => {
    if (isLogin) { setLoading(false); return; }
    api.me().then(setUser).catch(() => router.replace(`/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`)).finally(() => setLoading(false));
  }, [isLogin, router]);

  if (isLogin) return <>{children}</>;
  if (loading) return <div className="app-loading"><Signal size={24} /><span>正在连接工作台</span></div>;

  async function logout() { await api.logout().catch(() => undefined); router.replace('/login'); }

  return <div className="app-shell">
    <aside className="sidebar">
      <Link href="/radar" className="brand"><span className="brand-mark"><Signal size={19} /></span><span><strong>SignalDesk</strong><small>编辑工作台</small></span></Link>
      <div className="workspace-switch"><span className="workspace-avatar">S</span><span><b>SignalDesk</b><small>主工作区</small></span><ChevronRight size={15} /></div>
      <nav aria-label="主导航" className="main-nav">{nav.map(({ href, label, hint, icon: Icon }) => <Link key={href} href={href} className={cn('nav-item', pathname.startsWith(href) && 'active')}><Icon size={18} strokeWidth={1.8} /><span><b>{label}</b><small>{hint}</small></span></Link>)}</nav>
      <div className="sidebar-footer"><div className="connection"><span className="live-dot" /> API 已连接</div><div className="user-row"><span className="user-avatar"><UserRound size={15} /></span><span className="user-meta"><b>{user?.username || '编辑'}</b><small>{user?.role === 'admin' ? '管理员' : user?.role === 'viewer' ? '查看成员' : '编辑'}</small></span><button className="icon-button" title="退出登录" onClick={logout}><LogOut size={16} /></button></div></div>
    </aside>
    <main className="main-content"><header className="topbar"><div className="breadcrumb"><BookOpen size={15} /><span>编辑工作台</span><ChevronRight size={14} /><strong>{nav.find((item) => pathname.startsWith(item.href))?.label || '工作区'}</strong></div><div className="top-actions"><Link className="icon-button" href="/notifications" aria-label="通知"><Bell size={17} /></Link><span className="top-date">{new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric' }).format(new Date())}</span></div></header>{children}</main>
  </div>;
}
