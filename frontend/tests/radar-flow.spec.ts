import { expect, test, type Page } from '@playwright/test';
import { getRadarColumns, radarConfig } from '../src/features/radar/config';

const user = { user: { id: 'test-user', username: 'Test editor', role: 'editor' }, csrf_token: 'test-only-csrf' };

async function routeSession(page: Page) {
  await page.route('**/api/auth/me', route => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(user) }));
  await page.route('**/api/tags', route => route.fulfill({ json: { items: [], preferences: {} } }));
}

test('The page consumes the radar title, column order, and optional content settings', async ({ page }) => {
  await routeSession(page);
  await page.route('**/api/events**', route => route.fulfill({ json: { items: [{
    id: 'config-fixture', title: 'Configuration test event', status: 'observing', score: 82,
    tags: [{ id: 'tag', name: 'Configuration test tag', slug: 'fixture', weight: 1, blocked: false }],
    selection: { eligible: true, reason: 'Configuration test reason' },
  }], total: 1 } }));
  await page.goto('/radar');
  await expect(page.getByRole('heading', { name: radarConfig.title, exact: true })).toBeVisible();
  const labels = { interest: 'Interest', score: 'Score', status: 'Status', feedback: 'Feedback' };
  await expect(page.getByRole('columnheader')).toHaveText(['Event', ...getRadarColumns(radarConfig).map(column => labels[column]), '']);
  await expect(page.getByText('Configuration test tag', { exact: true })).toHaveCount(radarConfig.showTags ? 1 : 0);
  await expect(page.getByText('Selected · Configuration test reason', { exact: true })).toHaveCount(radarConfig.showSelectionReason ? 1 : 0);
  await expect(page.getByRole('link', { name: 'Configuration test event' })).toHaveAttribute('href', '/events/config-fixture');
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test('Search is debounced and out-of-order responses never overwrite the latest result', async ({ page }) => {
  await routeSession(page);
  const calls: string[] = [];
  await page.route('**/api/events**', async route => {
    const query = new URL(route.request().url()).searchParams.get('q') || '';
    calls.push(query);
    if (query === 'old') {
      await new Promise(resolve => setTimeout(resolve, 500));
      await route.fulfill({ json: { items: [{ id: 'old', title: 'Old result', status: 'observing', score: 40 }], total: 1 } });
      return;
    }
    if (query === 'new') {
      await new Promise(resolve => setTimeout(resolve, 20));
      await route.fulfill({ json: { items: [{ id: 'new', title: 'New result', status: 'candidate', score: 90 }], total: 1 } });
      return;
    }
    await route.fulfill({ json: { items: [], total: 0 } });
  });

  await page.goto('/radar');
  const search = page.getByLabel('Search events');
  await search.fill('mid');
  await search.fill('middle');
  await page.waitForTimeout(150);
  expect(calls).not.toContain('middle');

  await search.fill('old');
  await expect.poll(() => calls.includes('old')).toBe(true);
  await search.fill('new');
  await expect(page.getByText('New result')).toBeVisible();
  await page.waitForTimeout(550);
  await expect(page.getByText('New result')).toBeVisible();
  await expect(page.getByText('Old result')).toHaveCount(0);
  expect(calls.filter(query => query === 'old' || query === 'new')).toEqual(['old', 'new']);
});
