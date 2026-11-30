import { expect, test } from '@playwright/test';

test('效果分析旧地址回到雷达且不再请求分析接口', async ({ page }) => {
  const retiredRequests: string[] = [];
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    if (path.startsWith('/api/analytics') || path.startsWith('/api/publications')) retiredRequests.push(path);
    if (path === '/api/auth/me') return route.fulfill({ json: { user: { id: 'retirement-user', username: '测试编辑', role: 'editor' }, csrf_token: 'test-only-csrf' } });
    return route.fulfill({ json: { items: [], total: 0 } });
  });

  await page.goto('/analytics');
  await expect(page).toHaveURL(/\/radar$/);
  await expect(page.getByRole('heading', { name: '趋势雷达', exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: /效果分析/ })).toHaveCount(0);
  expect(retiredRequests).toEqual([]);
});
