import { expect, test, type Page } from '@playwright/test';

const scene = (seconds: number) => ({
  id: 'scene-one', duration_seconds: seconds, layout: 'overview', headline: '测试标题',
  narration: '测试口播', bullets: [], source_ids: ['source-fixture'], fact_ids: ['fact-fixture'], visual: {},
});
const plan = {
  event_id: 'event-fixture', report_id: 'report-fixture', title: '测试计划', hook: '测试钩子',
  variants: {
    '60s': { duration_seconds: 60, scenes: [scene(60)] },
    '90s': { duration_seconds: 90, scenes: [scene(90)] },
    '5min': { duration_seconds: 300, scenes: [scene(300)] },
  },
};

async function setup(page: Page) {
  await page.route('**/api/auth/me', route => route.fulfill({ json: { user: { id: 'editor', username: 'editor', role: 'editor' }, csrf_token: 'csrf' } }));
  await page.route('**/api/events/event-fixture', route => route.fulfill({ json: {
    event: { id: 'event-fixture', title: '测试事件', status: 'ready', score: 90 },
    project: { id: 'project-fixture', current_version: 1 }, plan, articles: [], snapshots: [],
    report: { event_id: 'event-fixture', summary: '测试报告', sources: [] }, jobs: [], artifacts: [],
  } }));
  await page.goto('/factory/project-fixture?event=event-fixture');
  await expect(page.getByRole('heading', { name: '内容工厂' })).toBeVisible();
}

test('渲染期间互斥并禁用编辑，保存完成后才提交渲染', async ({ page }) => {
  await setup(page);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await expect(page.getByRole('navigation', { name: '面包屑' })).toContainText('内容工厂');
  await page.screenshot({ path: 'test-results/factory-desktop.png', fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: 'test-results/factory-mobile.png', fullPage: true });
  let releaseSave!: () => void;
  const saveGate = new Promise<void>(resolve => { releaseSave = resolve; });
  let releaseRender!: () => void;
  const renderGate = new Promise<void>(resolve => { releaseRender = resolve; });
  let saveCalls = 0;
  let renderCalls = 0;
  await page.route('**/api/projects/project-fixture/plan', async route => {
    saveCalls += 1;
    await saveGate;
    await route.fulfill({ json: { version: 2, plan } });
  });
  await page.route('**/api/projects/project-fixture/render', async route => {
    renderCalls += 1;
    expect(route.request().postDataJSON().expected_version).toBe(2);
    await renderGate;
    await route.fulfill({ json: { job_id: 'render-job', status: 'queued' } });
  });

  await page.getByLabel('口播', { exact: true }).fill('修改中的口播');
  await page.getByRole('button', { name: '开始渲染' }).click();
  await expect(page.getByLabel('口播', { exact: true })).toBeDisabled();
  await expect(page.getByRole('button', { name: '开始渲染' })).toBeDisabled();
  await expect(page.getByRole('button', { name: '保存计划' })).toBeDisabled();
  expect(renderCalls).toBe(0);
  releaseSave();
  await expect.poll(() => renderCalls).toBe(1);
  await expect(page.getByRole('button', { name: '开始渲染' })).toBeDisabled();
  await expect(page.getByRole('button', { name: '保存计划' })).toBeDisabled();
  await expect(page.getByRole('button', { name: '提交重生', exact: true })).toBeDisabled();
  await expect(page.getByLabel('口播', { exact: true })).toBeDisabled();
  expect(saveCalls).toBe(1);
  releaseRender();
  await expect(page.getByRole('button', { name: '开始渲染' })).toBeEnabled();
  expect(renderCalls).toBe(1);
});

for (const [label, status] of [['409 冲突', 409], ['保存失败', 500]] as const) {
  test(`${label}时不提交后续渲染且保留编辑`, async ({ page }) => {
    await setup(page);
    let renderCalls = 0;
    await page.route('**/api/projects/project-fixture/plan', route => route.fulfill({ status, json: { detail: label } }));
    await page.route('**/api/projects/project-fixture/render', route => { renderCalls += 1; return route.fulfill({ json: { job_id: 'must-not-run' } }); });
    const narration = page.getByLabel('口播', { exact: true });
    await narration.fill('不要丢失的编辑');
    await page.getByRole('button', { name: '开始渲染' }).click();
    await expect(page.locator('.conflict-note')).toContainText(status === 409 ? '版本冲突' : '保存失败');
    await expect(narration).toHaveValue('不要丢失的编辑');
    expect(renderCalls).toBe(0);
  });
}
