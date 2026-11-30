import { Blocks, Factory, GitBranch, Radar, Settings, type LucideIcon } from 'lucide-react';

export type NavigationItem = {
  href: string;
  label: string;
  hint?: string;
  group: 'primary' | 'secondary';
  icon: LucideIcon;
};

// group 只控制入口的位置，不关闭路由，也不改变服务端权限。
export const navigationItems = [
  { href: '/radar', label: '趋势雷达', hint: '发现值得做的选题', group: 'primary', icon: Radar },
  { href: '/production', label: '生产看板', hint: '跟进制作与交付', group: 'primary', icon: Factory },
  { href: '/workflow', label: '工作流', hint: '配置采集与生成', group: 'primary', icon: GitBranch },
  { href: '/settings', label: '设置', group: 'secondary', icon: Settings },
  { href: '/plugins', label: '扩展插件', group: 'secondary', icon: Blocks },
] satisfies readonly NavigationItem[];

const contextualPages = [
  { prefix: '/events/', label: '事件详情', parent: '/radar' },
  { prefix: '/factory/', label: '内容工厂', parent: '/production' },
  { prefix: '/notifications', label: '通知设置', parent: null },
] as const;

export function resolveNavigation(pathname: string) {
  const context = contextualPages.find(page => pathname.startsWith(page.prefix));
  const activePath = context?.parent ?? pathname;
  const current = navigationItems.find(item => activePath === item.href || activePath.startsWith(`${item.href}/`));
  return { current, pageLabel: context?.label ?? current?.label ?? '工作台' };
}
