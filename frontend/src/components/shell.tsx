'use client';

import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { Bell, Blocks, ChevronRight, Factory, GitBranch, LogOut, Radar, Settings, Signal, UserRound } from 'lucide-react';
import { useEffect, useState, type ReactNode } from 'react';
import { api } from '@/lib/api';
import type { User } from '@/lib/types';
import { cn } from './utils';

const primaryNav = [
  { href: '/radar', label: '趋势雷达', hint: '发现值得做的选题', icon: Radar },
  { href: '/production', label: '生产看板', hint: '跟进制作与交付', icon: Factory },
  { href: '/workflow', label: '工作流', hint: '配置采集与生成', icon: GitBranch },
];
const secondaryNav = [
  { href: '/settings', label: '设置', icon: Settings },
  { href: '/plugins', label: '扩展插件', icon: Blocks },
];

export function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [loggingOut, setLoggingOut] = useState(false);
  const [logoutError, setLogoutError] = useState('');
  const isLogin = pathname === '/login';

  useEffect(() => {
    if (isLogin) { setLoading(false); return; }
    let active = true;
    setLoading(true);
    api.me().then(value => { if (active) setUser(value); }).catch(() => {
      if (active) router.replace(`/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`);
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [isLogin, router]);

  if (isLogin) return <>{children}</>;
  if (loading || !user) return <div className="app-loading"><Signal size={24} /><span>正在连接工作台</span></div>;

  const activeHref = pathname.startsWith('/events/') ? '/radar' : pathname.startsWith('/factory/') ? '/production' : pathname;
  const currentNav = [...primaryNav, ...secondaryNav].find(item => activeHref === item.href || activeHref.startsWith(`${item.href}/`));
  const pageLabel = pathname.startsWith('/events/') ? '事件详情' : pathname.startsWith('/factory/') ? '内容工厂' : pathname === '/notifications' ? '通知设置' : currentNav?.label || '工作台';

  async function logout() {
    if (loggingOut) return;
    setLoggingOut(true); setLogoutError('');
    try { await api.logout(); router.replace('/login'); }
    catch { setLogoutError('退出失败，请重试。'); setLoggingOut(false); }
  }

  function navLink(item: (typeof primaryNav)[number] | (typeof secondaryNav)[number]) {
    const Icon = item.icon;
    const active = currentNav?.href === item.href;
    return <Link key={item.href} href={item.href} className={cn('nav-item', active && 'active')} aria-current={active ? 'page' : undefined} title={item.label}>
      <Icon size={19} strokeWidth={1.8} aria-hidden="true" /><span><b>{item.label}</b>{'hint' in item && <small>{item.hint}</small>}</span>
    </Link>;
  }

  return <div className="app-shell">
    <a className="skip-link" href="#main-content">跳到主要内容</a>
    <aside className="sidebar">
      <Link href="/radar" className="brand" aria-label="SignalDesk 首页"><span className="brand-mark"><Signal size={20} aria-hidden="true" /></span><span><strong>SignalDesk</strong><small>选题 · 研究 · 制作</small></span></Link>
      <p className="nav-group-label">工作台</p>
      <nav aria-label="主导航" className="main-nav">{primaryNav.map(navLink)}</nav>
      <div className="sidebar-footer">
        <p className="nav-group-label">管理</p>
        <nav aria-label="辅助导航" className="secondary-nav">{secondaryNav.map(navLink)}</nav>
        <div className="user-row"><span className="user-avatar"><UserRound size={16} aria-hidden="true" /></span><span className="user-meta"><b>{user.username}</b><small>{user.role === 'admin' ? '管理员' : user.role === 'viewer' ? '查看成员' : '编辑'}</small></span><button className="icon-button signout-button" aria-label="退出登录" title="退出登录" disabled={loggingOut} onClick={logout}><LogOut size={17} aria-hidden="true" /><span className="signout-label">退出</span></button></div>
        {logoutError && <p className="logout-error" role="alert">{logoutError}</p>}
      </div>
    </aside>
    <main id="main-content" className="main-content" tabIndex={-1}>
      <header className="topbar"><nav aria-label="面包屑" className="breadcrumb"><Link href="/radar">工作台</Link><ChevronRight size={14} aria-hidden="true" />{currentNav && pageLabel !== currentNav.label && <><Link href={currentNav.href}>{currentNav.label}</Link><ChevronRight size={14} aria-hidden="true" /></>}<strong aria-current="page">{pageLabel}</strong></nav><Link className="notification-link" href="/notifications"><Bell size={16} aria-hidden="true" /><span>通知</span></Link></header>
      {children}
    </main>
  </div>;
}
