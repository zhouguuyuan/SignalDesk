import { expect, test, type Page } from '@playwright/test';

const user = { user: { id: 'test-user', username: '测试编辑', role: 'editor' }, csrf_token: 'test-only-csrf' };

async function routeSession(page: Page) {
  await page.route('**/api/auth/me', async (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(user) }));
  await page.route('**/api/auth/login', async (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(user) }));
  await page.route('**/api/auth/options', route => route.fulfill({ json: { login_mode: 'account', registration_enabled: false } }));
  await page.route('**/api/tags', route => route.fulfill({ json: { items: [], preferences: {} } }));
}

test.describe('production flow', () => {
  test('登录后显示真实空态而不是演示事件', async ({ page }) => {
    await routeSession(page);
    await page.route('**/api/events**', async (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ items: [], total: 0 }) }));
    await page.goto('/login');
    await page.getByLabel('用户名').fill('测试编辑');
    await page.getByLabel('密码').fill('password');
    await page.getByRole('button', { name: '登录工作台', exact: true }).click();
    await expect(page).toHaveURL(/\/radar$/);
    await expect(page.getByText('还没有可显示的事件')).toBeVisible();
    await expect(page.locator('.radar-table tbody tr')).toHaveCount(0);
  });

  test('API 离线时呈现错误与重试，而不是伪造任务', async ({ page }) => {
    await routeSession(page);
    await page.route('**/api/events**', async (route) => route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ detail: '后端未启动' }) }));
    await page.goto('/radar');
    await expect(page.getByText('暂时无法加载')).toBeVisible();
    await expect(page.getByText('后端未启动')).toBeVisible();
    await expect(page.getByRole('button', { name: '重试' })).toBeVisible();
  });

  test('移动布局没有横向页面滚动', async ({ page }) => {
    await routeSession(page);
    await page.route('**/api/events**', async (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ items: [], total: 0 }) }));
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/radar');
    await expect(page.getByRole('heading', { name: '趋势雷达', exact: true })).toBeVisible();
    const widths = await page.evaluate(() => ({ viewport: document.documentElement.clientWidth, scroll: document.documentElement.scrollWidth }));
    expect(widths.scroll).toBeLessThanOrEqual(widths.viewport);
    await page.screenshot({ path: 'test-results/radar-mobile.png', fullPage: true });
  });

  test('设置读取真实契约并以 weights 字段提交评分', async ({ page }) => {
    await routeSession(page);
    const weights = { relevance: .15, importance: .2, momentum: .15, information_gap: .25, timeliness: .1, virality: .1, producibility: .05 };
    let saved = false;
    await page.route('**/api/sources', route => route.fulfill({ json: { items: [] } }));
    await page.route('**/api/settings', route => route.fulfill({ json: { role: 'admin', scoring: weights, budget: { daily_limit_usd: 0 }, providers: { llm: { configured: false }, embedding: { configured: false }, asr: { configured: false } } } }));
    await page.route('**/api/settings/scoring', async route => {
      expect(route.request().postDataJSON()).toEqual({ weights }); saved = true;
      await route.fulfill({ json: { weights } });
    });
    await page.goto('/settings');
    await page.getByRole('button', { name: '评分权重', exact: true }).click();
    await expect(page.getByRole('slider')).toHaveCount(7);
    await page.getByRole('button', { name: '保存权重' }).click();
    await expect.poll(() => saved).toBe(true);
    await expect(page.getByText('评分权重已保存。')).toBeVisible();
  });

  test('编辑分镜后渲染会先保存新版本', async ({ page }) => {
    await routeSession(page);
    const scene = (seconds: number) => ({ id: 'one', duration_seconds: seconds, layout: 'overview', headline: '固定测试标题', narration: '固定测试口播', bullets: [], source_ids: ['source-fixture'], fact_ids: ['fact-fixture'], visual: {} });
    let plan = { event_id: 'event-fixture', report_id: 'report-fixture', title: '固定测试计划', hook: '固定测试', variants: { '60s': { duration_seconds: 60, scenes: [scene(60)] }, '90s': { duration_seconds: 90, scenes: [scene(90)] }, '5min': { duration_seconds: 300, scenes: [scene(300)] } } };
    let saved = false, rendered = false;
    await page.route('**/api/events/event-fixture', route => route.fulfill({ json: { event: { id: 'event-fixture', title: '固定测试事件', status: 'ready', score: 90 }, project: { id: 'project-fixture', current_version: saved ? 2 : 1 }, plan, articles: [], snapshots: [], report: { event_id: 'event-fixture', summary: '固定测试报告', sources: [{ id: 'source-fixture', title: '固定测试来源', url: 'https://example.org', excerpt: '固定测试原文' }] }, jobs: [], artifacts: rendered ? [{ id: 'preview-fixture', kind: 'preview_landscape:1', stale: false }, { id: 'bundle-fixture', kind: 'bundle', stale: false }] : [] } }));
    // 此 PNG 仅测试图片路由连接；真实排版另由 PPT 转图验证。
    await page.route('**/api/artifacts/preview-fixture/preview', route => route.fulfill({ contentType: 'image/png', body: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=', 'base64') }));
    await page.route('**/api/projects/project-fixture/plan', async route => {
      const body = route.request().postDataJSON(); expect(body.expected_version).toBe(1);
      expect(body.plan.variants['90s'].scenes[0].narration).toBe('编辑后的固定测试口播'); saved = true; plan = body.plan;
      await route.fulfill({ json: { version: 2, plan: body.plan } });
    });
    await page.route('**/api/projects/project-fixture/render', async route => {
      expect(saved).toBe(true); expect(route.request().postDataJSON().expected_version).toBe(2); rendered = true;
      await route.fulfill({ json: { job_id: 'fixture-render', status: 'queued' } });
    });
    await page.goto('/factory/project-fixture?event=event-fixture');
    await page.getByLabel('口播', { exact: true }).fill('编辑后的固定测试口播');
    await page.getByRole('button', { name: '开始渲染' }).click();
    await expect.poll(() => rendered).toBe(true);
    await expect(page.locator('.page-header .lede')).toContainText('版本 2');
    await page.getByRole('button', { name: '刷新产物' }).click();
    const preview = page.getByRole('img', { name: 'PPT 实际渲染预览：固定测试标题' });
    await expect(preview).toHaveAttribute('src', '/api/artifacts/preview-fixture/preview');
    await expect.poll(() => preview.evaluate((image: HTMLImageElement) => image.complete && image.naturalWidth > 0)).toBe(true);
    await expect(page.getByRole('link', { name: '下载素材包' })).toHaveAttribute('href', '/api/artifacts/bundle-fixture/download');
    await page.getByRole('button', { name: '60s', exact: true }).click();
    await expect(preview).toHaveCount(0);
    await expect(page.getByText('此版本暂无在线实际预览；完成素材包包含对应时长横竖 PPT 和口播')).toBeVisible();
    await page.getByLabel('PPT 预览方向').selectOption('portrait');
    await expect(page.getByText(/结构草稿（非 PPT 实际画面）/)).toBeVisible();
    await page.screenshot({ path: 'test-results/factory.png', fullPage: true });
  });

  test('切换后台任务后配置阻塞仍可见且能明确重试', async ({ page }) => {
    await routeSession(page); let retried = false;
    await page.route('**/api/events**', route => route.fulfill({ json: { items: [], total: 0 } }));
    await page.route('**/api/jobs', route => route.fulfill({ json: { items: [{ id: 'job-fixture', kind: 'research', status: retried ? 'queued' : 'blocked', error: retried ? null : '固定测试：缺少模型配置', event_id: 'event-fixture' }], total: 1 } }));
    await page.route('**/api/jobs/job-fixture/retry', async route => { retried = true; await route.fulfill({ json: { status: 'queued' } }); });
    await page.goto('/production');
    await expect(page.getByRole('tab', { name: /后台任务/ })).toBeVisible();
    await page.getByRole('tab', { name: /后台任务/ }).click();
    await expect(page.getByText('配置阻塞', { exact: true })).toBeVisible();
    await expect(page.getByRole('link', { name: '查看事件与产物 →' })).toHaveAttribute('href', '/events/event-fixture');
    await page.getByRole('button', { name: '重试', exact: true }).click();
    await expect.poll(() => retried).toBe(true);
    await expect(page.getByText('排队中', { exact: true })).toBeVisible();
  });
});
