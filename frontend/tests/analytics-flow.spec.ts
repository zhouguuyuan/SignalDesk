import { expect, test, type Page } from '@playwright/test';

async function session(page: Page) {
  await page.route('**/api/auth/me', route => route.fulfill({ json: { user: { id: 'fixture', username: '固定测试', role: 'editor' }, csrf_token: 'fixture-csrf' } }));
}

test('统计不混合窗口、不重复累加观测，已知零与缺失不同', async ({ page }) => {
  await session(page);
  await page.route('**/api/analytics', route => route.fulfill({ json: { publications: 3 } }));
  await page.route('**/api/publications', route => route.fulfill({ json: { items: [
    { id: 'p1', platform: '固定测试', published_at: '2026-11-25T00:00:00Z', metrics: [
      { window: '1h', recorded_at: '2026-11-25T01:00:00Z', views: 10 },
      { window: '24h', recorded_at: '2026-11-26T00:00:00Z', views: 50, completion_rate: 0.1 },
      { window: '24h', recorded_at: '2026-11-26T00:05:00Z', views: 100, completion_rate: 0.4 },
      { window: '7d', recorded_at: '2026-12-02T00:00:00Z', views: 1000 } ] },
    { id: 'p2', platform: '固定测试', published_at: '2026-11-26T00:00:00Z', metrics: [{ window: '7d', recorded_at: '2026-12-03T00:00:00Z', views: 10000 }] },
    { id: 'p3', platform: '固定测试', published_at: '2026-11-27T00:00:00Z', metrics: [{ window: '24h', recorded_at: '2026-11-28T00:00:00Z', views: 0, completion_rate: 0 }] },
  ] } }));
  await page.goto('/analytics');
  const views = page.locator('.metric-card').filter({ hasText: '已记录播放量（24h）' });
  await expect(views.locator('strong')).toHaveText('100');
  await expect(views.locator('small')).toHaveText('2 / 3 条有数据');
  await expect(page.locator('.metric-card').filter({ hasText: '平均单条完成率（24h）' }).locator('strong')).toHaveText('20%');
  await page.getByLabel(/统计窗口（每条发布/).selectOption('1h');
  await expect(page.locator('.metric-card').filter({ hasText: '已记录播放量（1h）' }).locator('strong')).toHaveText('10');
});

test('发布已保存但指标失败时只重试指标，不重复登记发布', async ({ page }) => {
  await session(page);
  let publications = 0, metrics = 0;
  await page.route('**/api/analytics', route => route.fulfill({ json: { publications: 0 } }));
  await page.route('**/api/publications', async route => {
    if (route.request().method() === 'GET') return route.fulfill({ json: { items: [] } });
    publications += 1;
    await route.fulfill({ json: { id: 'saved-publication' } });
  });
  await page.route('**/api/publications/saved-publication/metrics', async route => {
    metrics += 1;
    expect(route.request().postDataJSON()).toEqual({ window: '1h', views: 0 });
    await route.fulfill(metrics === 1 ? { status: 503, json: { detail: '固定测试：指标暂时不可用' } } : { json: { id: 'saved-metric' } });
  });
  await page.goto('/analytics');
  await page.getByLabel('事件 ID').fill('fixture-event');
  await page.getByLabel('发布标题').fill('固定测试发布');
  await page.getByLabel('发布时间').fill('2026-11-27T10:00');
  await page.getByLabel('视频时长（秒）').fill('90');
  await page.getByLabel('制作耗时（分钟）').fill('20');
  await page.getByLabel('指标观察窗口').selectOption('1h');
  await page.getByLabel('播放量（可选）').fill('0');
  await page.getByRole('button', { name: '录入反馈', exact: true }).click();
  await expect(page.getByText(/发布记录已保存，指标录入失败/)).toBeVisible();
  await expect(page.getByLabel('事件 ID')).toBeDisabled();
  await page.getByRole('button', { name: '重试指标', exact: true }).click();
  await expect(page.getByText('已录入发布记录和可用指标。')).toBeVisible();
  expect(publications).toBe(1);
  expect(metrics).toBe(2);
});
