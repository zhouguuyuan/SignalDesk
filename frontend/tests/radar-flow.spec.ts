import { expect, test, type Page } from '@playwright/test';
import { getRadarColumns, radarConfig } from '../src/features/radar/config';

const user = { user: { id: 'test-user', username: '测试编辑', role: 'editor' }, csrf_token: 'test-only-csrf' };

async function routeSession(page: Page) {
  await page.route('**/api/auth/me', route => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(user) }));
  await page.route('**/api/tags', route => route.fulfill({ json: { items: [], preferences: {} } }));
}

test('页面实际消费雷达标题、列顺序与可选内容配置', async ({ page }) => {
  await routeSession(page);
  await page.route('**/api/events**', route => route.fulfill({ json: { items: [{
    id: 'config-fixture', title: '配置消费测试事件', status: 'observing', score: 82,
    tags: [{ id: 'tag', name: '配置测试标签', slug: 'fixture', weight: 1, blocked: false }],
    selection: { eligible: true, reason: '配置测试理由' },
  }], total: 1 } }));
  await page.goto('/radar');
  await expect(page.getByRole('heading', { name: radarConfig.title, exact: true })).toBeVisible();
  const labels = { interest: '兴趣', score: '分数', status: '状态', feedback: '反馈' };
  await expect(page.getByRole('columnheader')).toHaveText(['事件', ...getRadarColumns(radarConfig).map(column => labels[column]), '']);
  await expect(page.getByText('配置测试标签', { exact: true })).toHaveCount(radarConfig.showTags ? 1 : 0);
  await expect(page.getByText('入选 · 配置测试理由', { exact: true })).toHaveCount(radarConfig.showSelectionReason ? 1 : 0);
  await expect(page.getByRole('link', { name: '配置消费测试事件' })).toHaveAttribute('href', '/events/config-fixture');
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test('搜索防抖且乱序响应不会覆盖最新结果', async ({ page }) => {
  await routeSession(page);
  const calls: string[] = [];
  await page.route('**/api/events**', async route => {
    const query = new URL(route.request().url()).searchParams.get('q') || '';
    calls.push(query);
    if (query === '旧') {
      await new Promise(resolve => setTimeout(resolve, 500));
      await route.fulfill({ json: { items: [{ id: 'old', title: '旧结果', status: 'observing', score: 40 }], total: 1 } });
      return;
    }
    if (query === '新') {
      await new Promise(resolve => setTimeout(resolve, 20));
      await route.fulfill({ json: { items: [{ id: 'new', title: '新结果', status: 'candidate', score: 90 }], total: 1 } });
      return;
    }
    await route.fulfill({ json: { items: [], total: 0 } });
  });

  await page.goto('/radar');
  const search = page.getByLabel('搜索事件');
  await search.fill('中');
  await search.fill('中间');
  await page.waitForTimeout(150);
  expect(calls).not.toContain('中间');

  await search.fill('旧');
  await expect.poll(() => calls.includes('旧')).toBe(true);
  await search.fill('新');
  await expect(page.getByText('新结果')).toBeVisible();
  await page.waitForTimeout(550);
  await expect(page.getByText('新结果')).toBeVisible();
  await expect(page.getByText('旧结果')).toHaveCount(0);
  expect(calls.filter(query => query === '旧' || query === '新')).toEqual(['旧', '新']);
});
