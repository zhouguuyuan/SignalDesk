import { expect, test, type Page } from '@playwright/test';

const event = { id: 'navigation-event', title: '用于界面回归的测试选题', status: 'researching', score: 82, article_count: 3, updated_at: '2026-11-30T08:00:00Z', tags: [{ id: 'ai', name: '人工智能' }], interest_score: 1.2, feedback: { likes: 2, dislikes: 0 } };

async function mockWorkspace(page: Page) {
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/api/auth/me') return route.fulfill({ json: { user: { id: 'navigation-user', username: '测试编辑', role: 'editor' }, csrf_token: 'test-only-csrf' } });
    if (path === '/api/auth/options') return route.fulfill({ json: { login_mode: 'account', registration_enabled: false } });
    if (path === '/api/events') return route.fulfill({ json: { items: [event], total: 1 } });
    if (path === '/api/jobs') return route.fulfill({ json: { items: [{ id: 'blocked-job', kind: 'render', event_id: event.id, status: 'blocked', error: '请先配置渲染程序', created_at: '2026-11-30T08:00:00Z' }], total: 1 } });
    return route.fulfill({ json: { items: [] } });
  });
}

async function expectNoPageOverflow(page: Page) {
  const widths = await page.evaluate(() => ({ viewport: document.documentElement.clientWidth, scroll: document.documentElement.scrollWidth }));
  expect(widths.scroll).toBeLessThanOrEqual(widths.viewport);
}

test('主导航聚焦三个流程，管理入口保留且没有分析和虚假状态', async ({ page }) => {
  await mockWorkspace(page);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto('/radar');
  const primary = page.getByRole('navigation', { name: '主导航', exact: true });
  await expect(primary.getByRole('link')).toHaveCount(3);
  await expect(primary.getByRole('link', { name: /趋势雷达/ })).toHaveAttribute('aria-current', 'page');
  const secondary = page.getByRole('navigation', { name: '辅助导航' });
  await expect(secondary.getByRole('link', { name: '设置', exact: true })).toBeVisible();
  await expect(secondary.getByRole('link', { name: '扩展插件', exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: /效果分析/ })).toHaveCount(0);
  await expect(page.getByText('API 已连接')).toHaveCount(0);
  await expect(page.locator('.workspace-switch')).toHaveCount(0);
  await expect(page.getByRole('link', { name: event.title, exact: true })).toBeVisible();
  await expectNoPageOverflow(page);
  await page.screenshot({ path: 'test-results/radar-desktop.png', fullPage: true });
});

test('手机导航有文字，事件保留状态，退出登录可操作', async ({ page }) => {
  await mockWorkspace(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/radar');
  await expect(page.getByRole('navigation', { name: '主导航', exact: true }).getByText('趋势雷达', { exact: true })).toBeVisible();
  await expect(page.getByRole('navigation', { name: '辅助导航' }).getByText('设置', { exact: true })).toBeVisible();
  await expect(page.locator('.radar-table .status-badge')).toBeVisible();
  await expect(page.locator('.radar-table .status-badge')).toHaveText('研究中');
  await expect(page.getByRole('button', { name: '退出登录' })).toBeVisible();
  await expectNoPageOverflow(page);
  await page.screenshot({ path: 'test-results/radar-populated-mobile.png', fullPage: true });
  await page.getByRole('button', { name: '退出登录' }).click();
  await expect(page).toHaveURL(/\/login$/);
});

test('生产看板通过明确入口查看阻塞任务，手机布局不溢出', async ({ page }) => {
  await mockWorkspace(page);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto('/production');
  await expect(page.getByRole('tab', { name: '内容生产' })).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByText('请先配置渲染程序')).toHaveCount(0);
  await page.screenshot({ path: 'test-results/production-desktop.png', fullPage: true });
  await page.getByRole('button', { name: /1 项后台任务需要处理/ }).click();
  await expect(page.getByRole('tabpanel', { name: '后台任务' })).toBeVisible();
  await expect(page.getByText('请先配置渲染程序')).toBeVisible();
  await expect(page.getByRole('button', { name: '重试', exact: true })).toBeVisible();
  await page.getByRole('tab', { name: /后台任务/ }).press('Home');
  await expect(page.getByRole('tab', { name: '内容生产' })).toBeFocused();
  await expect(page.getByRole('tabpanel', { name: '内容生产' })).toBeVisible();
  await page.getByRole('tab', { name: '内容生产' }).press('ArrowRight');
  await expect(page.getByRole('tabpanel', { name: '后台任务' })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await expectNoPageOverflow(page);
  await page.screenshot({ path: 'test-results/production-tasks-mobile.png', fullPage: true });
});
