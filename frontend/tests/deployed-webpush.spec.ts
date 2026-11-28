import { test, expect } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const ntfyUrl = process.env.SIGNALDESK_E2E_NTFY_URL?.replace(/\/+$/, '') || '';
const accessKey = process.env.SIGNALDESK_ACCESS_KEY || process.env.AMI_E2E_PASSWORD;
const proxy = process.env.SIGNALDESK_E2E_PROXY;
test.use({
  trace: 'off',
  viewport: { width: 390, height: 844 },
  ...(proxy ? { proxy: { server: proxy } } : {}),
});

test('仅密钥 Web Push 原生请求兼容、跨站拒绝与设备能力', async ({ page, request, context }) => {
  test.skip(!process.env.SIGNALDESK_E2E_BASE_URL || !ntfyUrl || !accessKey,
    '需显式设置 SIGNALDESK_E2E_BASE_URL、SIGNALDESK_E2E_NTFY_URL 和 SIGNALDESK_ACCESS_KEY');
  const output = process.env.AMI_KEY_EVIDENCE;
  test.skip(!output, '需显式设置证据目录');
  test.setTimeout(100_000);
  fs.mkdirSync(output!, { recursive: true });
  const origin = ntfyUrl;
  const url = origin + '/v1/webpush';
  expect((await request.post(url, { data: {}, maxRedirects: 0 })).status()).toBe(302);
  await page.goto(origin + '/_key');
  await page.getByLabel('访问密钥').fill(accessKey!);
  await page.getByRole('button', { name: '进入通知中心' }).click();
  await page.waitForURL('**/signaldesk');

  // 让浏览器自然生成 Origin / Sec-Fetch-Site，保留 ntfy 原生 text/plain 请求行为。
  const native = await page.evaluate(async () => {
    const response = await fetch('/v1/webpush', { method: 'POST', body: JSON.stringify({}) });
    return response.status;
  });
  expect(native).toBe(400); // 已通过代理，被 ntfy 的真实 JSON 字段校验拒绝；没有创建订阅。
  const json = await page.evaluate(async () => (await fetch('/v1/webpush', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}',
  })).status);
  expect(json).toBe(400);
  const headers = { Origin: origin, 'Sec-Fetch-Site': 'same-origin', 'Content-Type': 'application/json' };
  for (const extra of [{ Origin: 'https://example.org' }, { 'Sec-Fetch-Site': 'cross-site' },
    { 'Content-Type': 'application/x-www-form-urlencoded' }]) {
    expect((await page.request.post(url, { headers: { ...headers, ...extra }, data: '{}' })).status()).toBe(403);
  }
  expect((await page.request.post(url, { data: {} })).status()).toBe(403);
  expect((await page.request.put(url, { headers, data: '{}' })).status()).toBe(403);
  expect((await page.request.post(origin + '/signaldesk', { headers, data: '{}' })).status()).toBe(403);
  expect((await page.request.get(origin + '/v1/account/token')).status()).toBe(404);
  const denied = await page.request.post(url, { headers, data: {
    endpoint: 'https://fcm.googleapis.com/fcm/send/fixture-never-registered',
    auth: 'test-auth', p256dh: 'test-key', topics: ['not-the-team-topic'],
  } });
  expect(denied.status()).toBe(403); // ro ACL 不允许其它 topic，未储存虚构订阅。
  const ssrf = await page.request.post(url, { headers, data: {
    endpoint: 'https://127.0.0.1/push', auth: 'test-auth', p256dh: 'test-key', topics: ['signaldesk'],
  } });
  expect(ssrf.status()).toBe(400);

  const configResponse = await page.request.get(origin + '/config.js');
  expect(configResponse.status()).toBe(200);
  const configText = await configResponse.text();
  expect(configText).toMatch(/web_push_public_key[^\n]*[A-Za-z0-9_-]{80}/);
  expect(configText).toMatch(/enable_web_push["']?\s*:\s*true/);
  expect(configText).not.toMatch(/web-push-private-key|web_push_private_key|tk_[A-Za-z0-9]{20}/);
  const capability = await page.evaluate(async () => {
    const registration = await navigator.serviceWorker.register('/sw.js', { scope: '/' });
    await navigator.serviceWorker.ready;
    if (Notification.permission !== 'granted') {
      return { service_worker: 'registered', notification_permission: Notification.permission,
        browser_subscription: 'unverified', error: '设备尚未授权通知，未尝试绕过权限', phone_delivery: 'unverified' };
    }
    const config = (window as unknown as { config: { web_push_public_key: string } }).config;
    const key = config.web_push_public_key;
    const bytes = Uint8Array.from(atob(key.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0));
    let timer: ReturnType<typeof setTimeout> | undefined;
    try {
      const subscription = await Promise.race([
        registration.pushManager.subscribe({ applicationServerKey: bytes, userVisibleOnly: true }),
        new Promise<never>((_, reject) => { timer = setTimeout(() => reject(new Error('自动化浏览器订阅超时，真机送达未验证')), 20_000); }),
      ]);
      const data = subscription.toJSON();
      const response = await fetch('/v1/webpush', { method: 'POST', body: JSON.stringify({
        endpoint: data.endpoint, auth: data.keys?.auth, p256dh: data.keys?.p256dh, topics: ['signaldesk'],
      }) });
      const deleted = await fetch('/v1/webpush', { method: 'DELETE', body: JSON.stringify({ endpoint: data.endpoint }) });
      await subscription.unsubscribe();
      return { service_worker: 'registered', notification_permission: Notification.permission,
        subscription_http: response.status, unsubscribe_http: deleted.status, phone_delivery: 'unverified' };
    } catch (error) {
      return { service_worker: 'registered', notification_permission: Notification.permission,
        browser_subscription: 'unverified', error: error instanceof Error ? error.message.slice(0, 160) : '未知浏览器错误',
        phone_delivery: 'unverified' };
    } finally {
      if (timer) clearTimeout(timer);
    }
  });
  fs.writeFileSync(path.join(output!, 'webpush-capability.json'), JSON.stringify(capability, null, 2));
  expect(capability.service_worker).toBe('registered');
  if ('subscription_http' in capability) {
    expect(capability.subscription_http).toBe(200);
    expect(capability.unsubscribe_http).toBe(200);
  }
  await page.goto(origin + '/settings');
  await expect(page.getByRole('heading', { name: 'Notifications', exact: true })).toBeVisible();
  if (capability.notification_permission === 'granted') {
    await expect(page.getByText('Background notifications', { exact: true })).toBeVisible();
  } else {
    // 原生 ntfy 只有在设备授予通知权限后才显示后台开关；缺少权限不冒充订阅成功。
    await expect(page.getByText('Background notifications', { exact: true })).toHaveCount(0);
  }
  await page.screenshot({ path: path.join(output!, 'ntfy-background-settings.png'), fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await context.clearCookies();
  expect((await page.request.post(url, { headers, data: '{}', maxRedirects: 0 })).status()).toBe(302);
});
