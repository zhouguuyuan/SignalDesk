import { expect, test, type Page } from '@playwright/test';

const scene = (seconds: number) => ({
  id: 'scene-one', duration_seconds: seconds, layout: 'overview', headline: 'Test headline',
  narration: 'Test narration', bullets: [], source_ids: ['source-fixture'], fact_ids: ['fact-fixture'], visual: {},
});
const plan = {
  event_id: 'event-fixture', report_id: 'report-fixture', title: 'Test planning', hook: 'Test hook',
  variants: {
    '60s': { duration_seconds: 60, scenes: [scene(60)] },
    '90s': { duration_seconds: 90, scenes: [scene(90)] },
    '5min': { duration_seconds: 300, scenes: [scene(300)] },
  },
};

async function setup(page: Page) {
  await page.route('**/api/auth/me', route => route.fulfill({ json: { user: { id: 'editor', username: 'editor', role: 'editor' }, csrf_token: 'csrf' } }));
  await page.route('**/api/events/event-fixture', route => route.fulfill({ json: {
    event: { id: 'event-fixture', title: 'Test event', status: 'ready', score: 90 },
    project: { id: 'project-fixture', current_version: 1 }, plan, articles: [], snapshots: [],
    report: { event_id: 'event-fixture', summary: 'Test report', sources: [] }, jobs: [], artifacts: [],
  } }));
  await page.goto('/factory/project-fixture?event=event-fixture');
  await expect(page.getByRole('heading', { name: 'Content studio' })).toBeVisible();
}

test('Rendering locks the editor and is submitted only after the save completes', async ({ page }) => {
  await setup(page);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await expect(page.getByRole('navigation', { name: 'Breadcrumb' })).toContainText('Content studio');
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

  await page.getByLabel('Narration', { exact: true }).fill('Narration being edited');
  await page.getByRole('button', { name: 'Start rendering' }).click();
  await expect(page.getByLabel('Narration', { exact: true })).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Start rendering' })).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Save plan' })).toBeDisabled();
  expect(renderCalls).toBe(0);
  releaseSave();
  await expect.poll(() => renderCalls).toBe(1);
  await expect(page.getByRole('button', { name: 'Start rendering' })).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Save plan' })).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Submit regeneration', exact: true })).toBeDisabled();
  await expect(page.getByLabel('Narration', { exact: true })).toBeDisabled();
  expect(saveCalls).toBe(1);
  releaseRender();
  await expect(page.getByRole('button', { name: 'Start rendering' })).toBeEnabled();
  expect(renderCalls).toBe(1);
});

for (const [label, status] of [['409 conflict', 409], ['Could not save', 500]] as const) {
  test(`${label}: no follow-up render and the draft is kept`, async ({ page }) => {
    await setup(page);
    let renderCalls = 0;
    await page.route('**/api/projects/project-fixture/plan', route => route.fulfill({ status, json: { detail: label } }));
    await page.route('**/api/projects/project-fixture/render', route => { renderCalls += 1; return route.fulfill({ json: { job_id: 'must-not-run' } }); });
    const narration = page.getByLabel('Narration', { exact: true });
    await narration.fill('Draft that must not be lost');
    await page.getByRole('button', { name: 'Start rendering' }).click();
    await expect(page.locator('.conflict-note')).toContainText(status === 409 ? 'Version conflict' : 'Could not save');
    await expect(narration).toHaveValue('Draft that must not be lost');
    expect(renderCalls).toBe(0);
  });
}
