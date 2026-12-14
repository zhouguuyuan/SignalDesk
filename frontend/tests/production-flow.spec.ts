import { expect, test, type Page } from '@playwright/test';

const user = { user: { id: 'test-user', username: 'Test editor', role: 'editor' }, csrf_token: 'test-only-csrf' };

async function routeSession(page: Page) {
  await page.route('**/api/auth/me', async (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(user) }));
  await page.route('**/api/auth/login', async (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(user) }));
  await page.route('**/api/auth/options', route => route.fulfill({ json: { login_mode: 'account', registration_enabled: false } }));
  await page.route('**/api/tags', route => route.fulfill({ json: { items: [], preferences: {} } }));
}

test.describe('production flow', () => {
  test('After sign-in the page shows a real empty state instead of demo events', async ({ page }) => {
    await routeSession(page);
    await page.route('**/api/events**', async (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ items: [], total: 0 }) }));
    await page.goto('/login');
    await page.getByLabel('Username').fill('Test editor');
    await page.getByLabel('Password').fill('password');
    await page.getByRole('button', { name: 'Sign in to your workspace', exact: true }).click();
    await expect(page).toHaveURL(/\/radar$/);
    await expect(page.getByText('No events to display yet')).toBeVisible();
    await expect(page.getByRole('row')).toHaveCount(0);
  });

  test('An offline API shows an error and Retry instead of fabricated tasks', async ({ page }) => {
    await routeSession(page);
    await page.route('**/api/events**', async (route) => route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ detail: 'Backend is not running' }) }));
    await page.goto('/radar');
    await expect(page.getByText('Unable to load right now')).toBeVisible();
    await expect(page.getByText('Backend is not running')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Retry' })).toBeVisible();
  });

  test('The mobile layout has no horizontal page scroll', async ({ page }) => {
    await routeSession(page);
    await page.route('**/api/events**', async (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ items: [], total: 0 }) }));
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/radar');
    await expect(page.getByRole('heading', { name: 'Trend radar', exact: true })).toBeVisible();
    const widths = await page.evaluate(() => ({ viewport: document.documentElement.clientWidth, scroll: document.documentElement.scrollWidth }));
    expect(widths.scroll).toBeLessThanOrEqual(widths.viewport);
    await page.screenshot({ path: 'test-results/radar-mobile.png', fullPage: true });
  });

  test('Settings reads the real contract and submits scoring through the weights field', async ({ page }) => {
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
    await page.getByRole('button', { name: 'Scoring weights', exact: true }).click();
    await expect(page.getByRole('slider')).toHaveCount(7);
    await page.getByRole('button', { name: 'Save weights' }).click();
    await expect.poll(() => saved).toBe(true);
    await expect(page.getByText('Scoring weights saved.')).toBeVisible();
  });

  test('Rendering after editing a storyboard saves a new version first', async ({ page }) => {
    await routeSession(page);
    const scene = (seconds: number) => ({ id: 'one', duration_seconds: seconds, layout: 'overview', headline: 'Fixed test headline', narration: 'Fixed test narration', bullets: [], source_ids: ['source-fixture'], fact_ids: ['fact-fixture'], visual: {} });
    let plan = { event_id: 'event-fixture', report_id: 'report-fixture', title: 'Fixed test planning', hook: 'Fixed test hook', variants: { '60s': { duration_seconds: 60, scenes: [scene(60)] }, '90s': { duration_seconds: 90, scenes: [scene(90)] }, '5min': { duration_seconds: 300, scenes: [scene(300)] } } };
    let saved = false, rendered = false;
    await page.route('**/api/events/event-fixture', route => route.fulfill({ json: { event: { id: 'event-fixture', title: 'Fixed test event', status: 'ready', score: 90 }, project: { id: 'project-fixture', current_version: saved ? 2 : 1 }, plan, articles: [], snapshots: [], report: { event_id: 'event-fixture', summary: 'Synthetic test report', sources: [{ id: 'source-fixture', title: 'Synthetic test source', url: 'https://example.org', excerpt: 'Synthetic source text' }] }, jobs: [], artifacts: rendered ? [{ id: 'preview-fixture', kind: 'preview_landscape:1', stale: false }, { id: 'bundle-fixture', kind: 'bundle', stale: false }] : [] } }));
    // This PNG only exercises the image route; real layout is verified separately by rendering slides to images.
    await page.route('**/api/artifacts/preview-fixture/preview', route => route.fulfill({ contentType: 'image/png', body: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=', 'base64') }));
    await page.route('**/api/projects/project-fixture/plan', async route => {
      const body = route.request().postDataJSON(); expect(body.expected_version).toBe(1);
      expect(body.plan.variants['90s'].scenes[0].narration).toBe('Edited fixed test narration'); saved = true; plan = body.plan;
      await route.fulfill({ json: { version: 2, plan: body.plan } });
    });
    await page.route('**/api/projects/project-fixture/render', async route => {
      expect(saved).toBe(true); expect(route.request().postDataJSON().expected_version).toBe(2); rendered = true;
      await route.fulfill({ json: { job_id: 'fixture-render', status: 'queued' } });
    });
    await page.goto('/factory/project-fixture?event=event-fixture');
    await page.getByLabel('Narration', { exact: true }).fill('Edited fixed test narration');
    await page.getByRole('button', { name: 'Start rendering' }).click();
    await expect.poll(() => rendered).toBe(true);
    await expect(page.getByRole('main').getByText(/Fixed test planning · Version 2/)).toBeVisible();
    await page.getByRole('button', { name: 'Refresh artifacts' }).click();
    const preview = page.getByRole('img', { name: 'Rendered slide preview: Fixed test headline' });
    await expect(preview).toHaveAttribute('src', '/api/artifacts/preview-fixture/preview');
    await expect.poll(() => preview.evaluate((image: HTMLImageElement) => image.complete && image.naturalWidth > 0)).toBe(true);
    await expect(page.getByRole('link', { name: 'Download asset bundle' })).toHaveAttribute('href', '/api/artifacts/bundle-fixture/download');
    await page.getByRole('button', { name: '60s', exact: true }).click();
    await expect(preview).toHaveCount(0);
    await expect(page.getByText('No rendered online preview for this version yet. The completed bundle includes landscape/portrait slides and narration for this duration')).toBeVisible();
    await page.getByLabel('Slide preview orientation').selectOption('portrait');
    await expect(page.getByText('60s / Structure draft (not rendered slides)', { exact: true })).toBeVisible();
    await page.screenshot({ path: 'test-results/factory.png', fullPage: true });
  });

  test('After switching to background tasks, configuration-required jobs stay visible and can be retried explicitly', async ({ page }) => {
    await routeSession(page); let retried = false;
    await page.route('**/api/events**', route => route.fulfill({ json: { items: [], total: 0 } }));
    await page.route('**/api/jobs', route => route.fulfill({ json: { items: [{ id: 'job-fixture', kind: 'research', status: retried ? 'queued' : 'blocked', error: retried ? null : 'Fixture: model configuration missing', event_id: 'event-fixture' }], total: 1 } }));
    await page.route('**/api/jobs/job-fixture/retry', async route => { retried = true; await route.fulfill({ json: { status: 'queued' } }); });
    await page.goto('/production');
    await expect(page.getByRole('tab', { name: /Background tasks/ })).toBeVisible();
    await page.getByRole('tab', { name: /Background tasks/ }).click();
    await expect(page.getByText('Configuration required', { exact: true })).toBeVisible();
    await expect(page.getByRole('link', { name: 'View event and artifacts →' })).toHaveAttribute('href', '/events/event-fixture');
    await page.getByRole('button', { name: 'Retry', exact: true }).click();
    await expect.poll(() => retried).toBe(true);
    await expect(page.getByText('Queued', { exact: true })).toBeVisible();
  });
});
