import { Blocks, Factory, GitBranch, Radar, Settings, type LucideIcon } from 'lucide-react';

export type NavigationItem = {
  href: string;
  label: string;
  hint?: string;
  group: 'primary' | 'secondary';
  icon: LucideIcon;
};

// group controls navigation placement only; it neither disables routes nor changes server permissions.
export const navigationItems = [
  { href: '/radar', label: 'Trend radar', hint: 'Discover stories worth covering', group: 'primary', icon: Radar },
  { href: '/production', label: 'Production board', hint: 'Track production and delivery', group: 'primary', icon: Factory },
  { href: '/workflow', label: 'Workflow', hint: 'Configure collection and generation', group: 'primary', icon: GitBranch },
  { href: '/settings', label: 'Settings', group: 'secondary', icon: Settings },
  { href: '/plugins', label: 'Extensions', group: 'secondary', icon: Blocks },
] satisfies readonly NavigationItem[];

const contextualPages = [
  { prefix: '/events/', label: 'Event details', parent: '/radar' },
  { prefix: '/factory/', label: 'Content studio', parent: '/production' },
  { prefix: '/notifications', label: 'Notification settings', parent: null },
] as const;

export function resolveNavigation(pathname: string) {
  const context = contextualPages.find(page => pathname.startsWith(page.prefix));
  const activePath = context?.parent ?? pathname;
  const current = navigationItems.find(item => activePath === item.href || activePath.startsWith(`${item.href}/`));
  return { current, pageLabel: context?.label ?? current?.label ?? 'Workspace' };
}
