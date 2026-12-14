import { expect, test, type Page } from '@playwright/test';

const event = { id: 'navigation-event', title: 'Synthetic story for UI regression', status: 'researching', score: 82, article_count: 3, updated_at: '2026-11-30T08:00:00Z', tags: [{ id: 'ai', name: 'Artificial intelligence' }], interest_score: 1.2, feedback: { likes: 2, dislikes: 0 } };

async function mockWorkspace(page: Page) {
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/api/auth/me') return route.fulfill({ json: { user: { id: 'navigation-user', username: 'test-editor', role: 'editor' }, csrf_token: 'test-only-csrf' } });
    if (path === '/api/auth/options') return route.fulfill({ json: { login_mode: 'account', registration_enabled: false } });
    if (path === '/api/events') return route.fulfill({ json: { items: [event], total: 1 } });
    if (path === '/api/jobs') return route.fulfill({ json: { items: [{ id: 'blocked-job', kind: 'render', event_id: event.id, status: 'blocked', error: 'Configure the renderer first', created_at: '2026-11-30T08:00:00Z' }], total: 1 } });
    return route.fulfill({ json: { items: [] } });
  });
}

async function expectNoPageOverflow(page: Page) {
  const widths = await page.evaluate(() => ({ viewport: document.documentElement.clientWidth, scroll: document.documentElement.scrollWidth }));
  expect(widths.scroll).toBeLessThanOrEqual(widths.viewport);
}

test('Main navigation focuses on three flows, retains administration, and shows no analytics or fabricated status', async ({ page }) => {
  await mockWorkspace(page);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto('/radar');
  const primary = page.getByRole('navigation', { name: 'Main navigation', exact: true });
  await expect(primary.getByRole('link')).toHaveCount(3);
  await expect(primary.getByRole('link', { name: /Trend radar/ })).toHaveAttribute('aria-current', 'page');
  const secondary = page.getByRole('navigation', { name: 'Secondary navigation' });
  await expect(secondary.getByRole('link', { name: 'Settings', exact: true })).toBeVisible();
  await expect(secondary.getByRole('link', { name: 'Extensions', exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: /Performance analytics/ })).toHaveCount(0);
  await expect(page.getByText('API Connected')).toHaveCount(0);
  await expect(page.locator('.workspace-switch')).toHaveCount(0);
  await expect(page.getByRole('link', { name: event.title, exact: true })).toBeVisible();
  await expectNoPageOverflow(page);
  await page.screenshot({ path: 'test-results/radar-desktop.png', fullPage: true });
});

test('Mobile navigation has labels, events retain status, and sign-out works', async ({ page }) => {
  await mockWorkspace(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/radar');
  await expect(page.getByRole('navigation', { name: 'Main navigation', exact: true }).getByText('Trend radar', { exact: true })).toBeVisible();
  await expect(page.getByRole('navigation', { name: 'Secondary navigation' }).getByText('Settings', { exact: true })).toBeVisible();
  await expect(page.getByRole('table').getByText('Researching', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible();
  await expectNoPageOverflow(page);
  await page.screenshot({ path: 'test-results/radar-populated-mobile.png', fullPage: true });
  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page).toHaveURL(/\/login$/);
});

test('Production board exposes blocked tasks through explicit entry points without mobile overflow', async ({ page }) => {
  await mockWorkspace(page);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto('/production');
  await expect(page.getByRole('tab', { name: 'Content production' })).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByText('Configure the renderer first')).toHaveCount(0);
  await page.screenshot({ path: 'test-results/production-desktop.png', fullPage: true });
  await page.getByRole('button', { name: /1 background tasks need attention/ }).click();
  await expect(page.getByRole('tabpanel', { name: 'Background tasks' })).toBeVisible();
  await expect(page.getByText('Configure the renderer first')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Retry', exact: true })).toBeVisible();
  await page.getByRole('tab', { name: /Background tasks/ }).press('Home');
  await expect(page.getByRole('tab', { name: 'Content production' })).toBeFocused();
  await expect(page.getByRole('tabpanel', { name: 'Content production' })).toBeVisible();
  await page.getByRole('tab', { name: 'Content production' }).press('ArrowRight');
  await expect(page.getByRole('tabpanel', { name: 'Background tasks' })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await expectNoPageOverflow(page);
  await page.screenshot({ path: 'test-results/production-tasks-mobile.png', fullPage: true });
});
