'use client';

import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { Bell, ChevronRight, LogOut, Signal, UserRound } from 'lucide-react';
import { navigationItems, resolveNavigation, type NavigationItem } from '@/config/navigation';
import { siteConfig } from '@/config/site';
import { useEffect, useState, type ReactNode } from 'react';
import { api } from '@/lib/api';
import type { User } from '@/lib/types';
import { cn } from './utils';

const primaryNav = navigationItems.filter(item => item.group === 'primary');
const secondaryNav = navigationItems.filter(item => item.group === 'secondary');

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
  if (loading || !user) return <div className="app-loading"><Signal size={24} /><span>Connecting to the workspace</span></div>;

  const { current: currentNav, pageLabel } = resolveNavigation(pathname);

  async function logout() {
    if (loggingOut) return;
    setLoggingOut(true); setLogoutError('');
    try { await api.logout(); router.replace('/login'); }
    catch { setLogoutError('Could not sign out. Please try again.'); setLoggingOut(false); }
  }

  function navLink(item: NavigationItem) {
    const Icon = item.icon;
    const active = currentNav?.href === item.href;
    return <Link key={item.href} href={item.href} className={cn('nav-item', active && 'active')} aria-current={active ? 'page' : undefined} title={item.label}>
      <Icon size={19} strokeWidth={1.8} aria-hidden="true" /><span><b>{item.label}</b>{'hint' in item && <small>{item.hint}</small>}</span>
    </Link>;
  }

  return <div className="app-shell">
    <a className="skip-link" href="#main-content">Skip to main content</a>
    <aside className="sidebar">
      <Link href="/radar" className="brand" aria-label={`${siteConfig.name} home`}><span className="brand-mark"><Signal size={20} aria-hidden="true" /></span><span><strong>{siteConfig.name}</strong><small>{siteConfig.tagline}</small></span></Link>
      <p className="nav-group-label">Workspace</p>
      <nav aria-label="Main navigation" className="main-nav">{primaryNav.map(navLink)}</nav>
      <div className="sidebar-footer">
        <p className="nav-group-label">Administration</p>
        <nav aria-label="Secondary navigation" className="secondary-nav">{secondaryNav.map(navLink)}</nav>
        <div className="user-row"><span className="user-avatar"><UserRound size={16} aria-hidden="true" /></span><span className="user-meta"><b>{user.username}</b><small>{user.role === 'admin' ? 'Administrator' : user.role === 'viewer' ? 'Viewer' : 'Editor'}</small></span><button className="icon-button signout-button" aria-label="Sign out" title="Sign out" disabled={loggingOut} onClick={logout}><LogOut size={17} aria-hidden="true" /><span className="signout-label">Sign out</span></button></div>
        {logoutError && <p className="logout-error" role="alert">{logoutError}</p>}
      </div>
    </aside>
    <main id="main-content" className="main-content" tabIndex={-1}>
      <header className="topbar"><nav aria-label="Breadcrumb" className="breadcrumb"><Link href="/radar">Workspace</Link><ChevronRight size={14} aria-hidden="true" />{currentNav && pageLabel !== currentNav.label && <><Link href={currentNav.href}>{currentNav.label}</Link><ChevronRight size={14} aria-hidden="true" /></>}<strong aria-current="page">{pageLabel}</strong></nav><Link className="notification-link" href="/notifications"><Bell size={16} aria-hidden="true" /><span>Notifications</span></Link></header>
      {children}
    </main>
  </div>;
}
