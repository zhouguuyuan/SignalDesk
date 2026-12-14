import { expect, test, type Page } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  await page.route('**/api/auth/me', route => route.fulfill({ json: { user: { id: 'fixture-user', username: 'member', role: 'editor' }, csrf_token: 'csrf-fixture' } }));
  await page.route('**/api/tags', route => route.fulfill({ json: { items: [], preferences: { enabled: true, threshold: 0.85, exploration_rate: 0.1 } } }));
  await page.route('**/api/events**', route => route.fulfill({ json: { items: [], total: 0 } }));
});

async function routeOptions(page: Page, options: { login_mode: 'key' | 'account'; registration_enabled: boolean }) {
  await page.route('**/api/auth/options', route => route.fulfill({ json: options }));
}

test('Default key mode retains single-key sign-in', async ({ page }) => {
  await routeOptions(page, { login_mode: 'key', registration_enabled: false });
  let keyBody: unknown;
  await page.route('**/api/auth/key', async route => {
    keyBody = route.request().postDataJSON();
    await route.fulfill({ json: { user: { id: 'key-user', username: 'team', role: 'editor' }, csrf_token: 'csrf-key' } });
  });
  await page.goto('/login');
  await expect(page.getByLabel('Access key')).toBeVisible();
  await expect(page.getByLabel('Username')).toHaveCount(0);
  await page.getByLabel('Access key').fill('shared-key');
  await page.getByRole('button', { name: 'Open workspace' }).click();
  await expect.poll(() => keyBody).toEqual({ key: 'shared-key' });
  await expect(page).toHaveURL(/\/radar$/);
});

test('Account mode signs in with a username and password', async ({ page }) => {
  await routeOptions(page, { login_mode: 'account', registration_enabled: false });
  let loginBody: unknown;
  await page.route('**/api/auth/login', async route => {
    loginBody = route.request().postDataJSON();
    await route.fulfill({ json: { user: { id: 'account-user', username: 'editor', role: 'editor' }, csrf_token: 'csrf-account' } });
  });
  await page.goto('/login');
  await page.getByLabel('Username').fill('editor');
  await page.getByLabel('Password', { exact: true }).fill('correct horse battery staple');
  await page.getByRole('button', { name: 'Sign in to your workspace' }).click();
  await expect.poll(() => loginBody).toEqual({ username: 'editor', password: 'correct horse battery staple' });
  await expect(page).toHaveURL(/\/radar$/);
});

test('Open registration validates fields and navigates using the successful CSRF response', async ({ page }) => {
  await routeOptions(page, { login_mode: 'account', registration_enabled: true });
  let registerBody: unknown;
  await page.route('**/api/auth/register', async route => {
    registerBody = route.request().postDataJSON();
    await route.fulfill({ status: 201, json: { user: { id: 'new-user', username: 'new_user', role: 'editor' }, csrf_token: 'csrf-register' } });
  });
  await page.route('**/api/auth/me', route => route.fulfill({ json: { user: { id: 'new-user', username: 'new_user', role: 'editor' }, csrf_token: 'csrf-register' } }));
  await page.route('**/api/tags', route => route.fulfill({ json: { items: [], preferences: { enabled: true, threshold: 0.85, exploration_rate: 0.1 } } }));
  await page.route('**/api/events**', route => route.fulfill({ json: { items: [], total: 0 } }));
  await page.goto('/login?register=1&next=/radar');
  await expect(page.getByLabel('Registration key')).toBeVisible();
  await page.getByLabel('Username').fill('new_user');
  await page.getByLabel('Password', { exact: true }).fill('long-enough-password');
  await page.getByLabel('Confirm password').fill('different-password');
  await page.getByLabel('Registration key').fill('team-registration-key');
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page.locator('form').getByRole('alert')).toContainText('The passwords do not match');
  await page.getByLabel('Confirm password').fill('long-enough-password');
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect.poll(() => registerBody).toEqual({ username: 'new_user', password: 'long-enough-password', registration_key: 'team-registration-key' });
  await expect(page).toHaveURL(/\/radar$/);
});

test('Invalid registration keys remain failures and closed registration hides the form', async ({ page }) => {
  let registrationOpen = true;
  await page.route('**/api/auth/options', route => route.fulfill({ json: { login_mode: 'account', registration_enabled: registrationOpen } }));
  await page.route('**/api/auth/register', route => route.fulfill({ status: 422, json: { detail: 'Invalid registration key.' } }));
  await page.goto('/login?register=1');
  await page.getByLabel('Username').fill('valid_user');
  await page.getByLabel('Password', { exact: true }).fill('long-enough-password');
  await page.getByLabel('Confirm password').fill('long-enough-password');
  await page.getByLabel('Registration key').fill('wrong-key');
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page.locator('form').getByRole('alert')).toContainText('Invalid registration key');
  await expect(page).toHaveURL(/\/login\?register=1$/);

  registrationOpen = false;
  await page.reload();
  await expect(page.getByLabel('Registration key')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Create an account with a registration key' })).toHaveCount(0);
  await expect(page.getByLabel('Username')).toBeVisible();
});
