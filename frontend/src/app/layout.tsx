import type { Metadata } from 'next';
import './globals.css';
import { Shell } from '@/components/shell';

import { siteConfig } from '@/config/site';

export const metadata: Metadata = { title: siteConfig.pageTitle, description: siteConfig.description };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="zh-CN"><body><Shell>{children}</Shell></body></html>;
}
