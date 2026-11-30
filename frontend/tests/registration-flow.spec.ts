import { expect, test, type Page } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  await page.route('**/api/auth/me', route => route.fulfill({ json: { user: { id: 'fixture-user', username: 'member', role: 'editor' }, csrf_token: 'csrf-fixture' } }));
  await page.route('**/api/tags', route => route.fulfill({ json: { items: [], preferences: { enabled: true, threshold: 0.85, exploration_rate: 0.1 } } }));
  await page.route('**/api/events**', route => route.fulfill({ json: { items: [], total: 0 } }));
});

async function routeOptions(page: Page, options: { login_mode: 'key' | 'account'; registration_enabled: boolean }) {
  await page.route('**/api/auth/options', route => route.fulfill({ json: options }));
}

test('默认 key 模式保留单密钥登录', async ({ page }) => {
  await routeOptions(page, { login_mode: 'key', registration_enabled: false });
  let keyBody: unknown;
  await page.route('**/api/auth/key', async route => {
    keyBody = route.request().postDataJSON();
    await route.fulfill({ json: { user: { id: 'key-user', username: 'team', role: 'editor' }, csrf_token: 'csrf-key' } });
  });
  await page.goto('/login');
  await expect(page.getByLabel('访问密钥')).toBeVisible();
  await expect(page.getByLabel('用户名')).toHaveCount(0);
  await page.getByLabel('访问密钥').fill('shared-key');
  await page.getByRole('button', { name: '进入工作台' }).click();
  await expect.poll(() => keyBody).toEqual({ key: 'shared-key' });
  await expect(page).toHaveURL(/\/radar$/);
});

test('account 模式使用用户名密码登录', async ({ page }) => {
  await routeOptions(page, { login_mode: 'account', registration_enabled: false });
  let loginBody: unknown;
  await page.route('**/api/auth/login', async route => {
    loginBody = route.request().postDataJSON();
    await route.fulfill({ json: { user: { id: 'account-user', username: 'editor', role: 'editor' }, csrf_token: 'csrf-account' } });
  });
  await page.goto('/login');
  await page.getByLabel('用户名').fill('editor');
  await page.getByLabel('密码', { exact: true }).fill('correct horse battery staple');
  await page.getByRole('button', { name: '登录工作台' }).click();
  await expect.poll(() => loginBody).toEqual({ username: 'editor', password: 'correct horse battery staple' });
  await expect(page).toHaveURL(/\/radar$/);
});

test('开放注册校验字段并在成功后使用 csrf 响应跳转', async ({ page }) => {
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
  await expect(page.getByLabel('注册密钥')).toBeVisible();
  await page.getByLabel('用户名').fill('new_user');
  await page.getByLabel('密码', { exact: true }).fill('long-enough-password');
  await page.getByLabel('确认密码').fill('different-password');
  await page.getByLabel('注册密钥').fill('team-registration-key');
  await page.getByRole('button', { name: '创建账号' }).click();
  await expect(page.locator('form').getByRole('alert')).toContainText('两次输入的密码不一致');
  await page.getByLabel('确认密码').fill('long-enough-password');
  await page.getByRole('button', { name: '创建账号' }).click();
  await expect.poll(() => registerBody).toEqual({ username: 'new_user', password: 'long-enough-password', registration_key: 'team-registration-key' });
  await expect(page).toHaveURL(/\/radar$/);
});

test('无效邀请码不伪装成功，关闭注册不显示注册表单', async ({ page }) => {
  let registrationOpen = true;
  await page.route('**/api/auth/options', route => route.fulfill({ json: { login_mode: 'account', registration_enabled: registrationOpen } }));
  await page.route('**/api/auth/register', route => route.fulfill({ status: 422, json: { detail: '注册密钥无效。' } }));
  await page.goto('/login?register=1');
  await page.getByLabel('用户名').fill('valid_user');
  await page.getByLabel('密码', { exact: true }).fill('long-enough-password');
  await page.getByLabel('确认密码').fill('long-enough-password');
  await page.getByLabel('注册密钥').fill('wrong-key');
  await page.getByRole('button', { name: '创建账号' }).click();
  await expect(page.locator('form').getByRole('alert')).toContainText('注册密钥无效');
  await expect(page).toHaveURL(/\/login\?register=1$/);

  registrationOpen = false;
  await page.reload();
  await expect(page.getByLabel('注册密钥')).toHaveCount(0);
  await expect(page.getByRole('button', { name: '凭注册密钥创建账号' })).toHaveCount(0);
  await expect(page.getByLabel('用户名')).toBeVisible();
});
