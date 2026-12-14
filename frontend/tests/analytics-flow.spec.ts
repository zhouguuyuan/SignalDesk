import { expect, test } from '@playwright/test';

test('The retired analytics URL redirects to the radar without calling analytics APIs', async ({ page }) => {
  const retiredRequests: string[] = [];
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    if (path.startsWith('/api/analytics') || path.startsWith('/api/publications')) retiredRequests.push(path);
    if (path === '/api/auth/me') return route.fulfill({ json: { user: { id: 'retirement-user', username: 'Test editor', role: 'editor' }, csrf_token: 'test-only-csrf' } });
    return route.fulfill({ json: { items: [], total: 0 } });
  });

  await page.goto('/analytics');
  await expect(page).toHaveURL(/\/radar$/);
  await expect(page.getByRole('heading', { name: 'Trend radar', exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: /Analytics/i })).toHaveCount(0);
  expect(retiredRequests).toEqual([]);
});
