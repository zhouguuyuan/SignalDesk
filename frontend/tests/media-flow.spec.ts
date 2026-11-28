import { expect, test, type Page } from '@playwright/test';

const user = { user: { id: 'media-user', username: '测试编辑', role: 'editor' }, csrf_token: 'media-test-csrf' };

async function routeSession(page: Page) {
  await page.route('**/api/auth/me', route => route.fulfill({ json: user }));
}

test.describe('recording upload and alignment flow', () => {
  test('上传使用 multipart 和 CSRF，并通过 jobs retry 路径重试 blocked 任务', async ({ page }) => {
    await routeSession(page);
    let uploadCalls = 0;
    let alignCalls = 0;
    let retryCalls = 0;
    await page.route('**/api/events/media-fixture', route => route.fulfill({ json: {
      event: { id: 'media-fixture', title: '录制测试事件', status: 'ready', score: 80 },
      articles: [], snapshots: [], jobs: retryCalls ? [{ id: 'align-fixture', kind: 'align', status: 'queued', attempts: 2 }] : alignCalls ? [{ id: 'align-fixture', kind: 'align', status: 'blocked', error: '固定测试：ASR 未配置' }] : [],
    } }));
    await page.route('**/api/events/media-fixture/media', async route => {
      uploadCalls += 1;
      const request = route.request();
      expect(request.headers()['content-type']).toMatch(/^multipart\/form-data; boundary=/);
      expect(request.headers()['x-csrf-token']).toBe('media-test-csrf');
      expect(request.postData()).not.toMatch(/^\s*\{/);
      await route.fulfill({ json: { id: 'media-id-fixture', event_id: 'media-fixture', size: 7 } });
    });
    await page.route('**/api/media/media-id-fixture/align', async route => {
      alignCalls += 1;
      expect(route.request().headers()['x-csrf-token']).toBe('media-test-csrf');
      await route.fulfill({ json: { job_id: 'align-fixture', status: 'blocked' } });
    });
    await page.route('**/api/jobs/align-fixture/retry', async route => {
      retryCalls += 1;
      expect(route.request().headers()['x-csrf-token']).toBe('media-test-csrf');
      await route.fulfill({ json: { status: 'queued' } });
    });

    await page.goto('/events/media-fixture');
    const file = { name: 'recording.webm', mimeType: 'audio/webm', buffer: Buffer.from('fixture-media') };
    await page.getByLabel('录制文件').setInputFiles(file);
    await expect.poll(() => uploadCalls).toBe(0);
    await page.getByRole('button', { name: '上传录制' }).click();
    await expect.poll(() => uploadCalls).toBe(1);
    await expect(page.getByText(/录制已上传/)).toBeVisible();
    await expect(page.getByText('尚未提交对齐。')).toBeVisible();
    await expect.poll(() => alignCalls).toBe(0);

    await page.getByRole('button', { name: '提交对齐' }).click();
    await expect.poll(() => alignCalls).toBe(1);
    await expect(page.getByText('配置阻塞', { exact: true })).toBeVisible();
    await expect(page.getByText('需要配置后重试')).toBeVisible();
    await expect(page.getByText('对齐错误：固定测试：ASR 未配置')).toBeVisible();

    await page.getByRole('button', { name: '重试对齐' }).click();
    await expect.poll(() => retryCalls).toBe(1);
    await expect.poll(() => uploadCalls).toBe(1);
    await expect(page.getByText('排队中', { exact: true })).toBeVisible();
  });

  test('刷新后保留已有 blocked 任务，选择新文件不会串上旧任务', async ({ page }) => {
    await routeSession(page);
    await page.route('**/api/events/media-refresh', route => route.fulfill({ json: {
      event: { id: 'media-refresh', title: '刷新测试事件', status: 'ready', score: 80 },
      articles: [], snapshots: [], jobs: [{ id: 'align-refresh', kind: 'align', status: 'blocked', error: '固定测试：需要配置' }],
    } }));

    await page.goto('/events/media-refresh');
    await expect(page.getByText('配置阻塞', { exact: true })).toBeVisible();
    await expect(page.getByText('已有对齐任务')).toBeVisible();

    await page.getByLabel('录制文件').setInputFiles({ name: 'replacement.webm', mimeType: 'audio/webm', buffer: Buffer.from('replacement') });
    await expect(page.getByText('已有对齐任务')).not.toBeVisible();
    await expect(page.getByRole('button', { name: '上传录制' })).toBeEnabled();
    // 新文件尚未上传，不能沿用旧 media_id 直接提交对齐。
    await expect(page.getByRole('button', { name: '提交对齐' })).toBeDisabled();
  });

  test('succeeded 任务显示 ASR 已完成而不是未完成', async ({ page }) => {
    await routeSession(page);
    let uploadCalls = 0;
    let alignCalls = 0;
    await page.route('**/api/events/media-success', route => route.fulfill({ json: {
      event: { id: 'media-success', title: '完成测试事件', status: 'ready', score: 80 },
      articles: [], snapshots: [], jobs: alignCalls ? [{ id: 'align-success', kind: 'align', status: 'succeeded' }] : [],
    } }));
    await page.route('**/api/events/media-success/media', async route => {
      uploadCalls += 1;
      await route.fulfill({ json: { id: 'media-success-file', event_id: 'media-success', size: 7 } });
    });
    await page.route('**/api/media/media-success-file/align', async route => {
      alignCalls += 1;
      await route.fulfill({ json: { job_id: 'align-success', status: 'succeeded' } });
    });

    await page.goto('/events/media-success');
    await page.getByLabel('录制文件').setInputFiles({ name: 'finished.webm', mimeType: 'audio/webm', buffer: Buffer.from('finished') });
    await page.getByRole('button', { name: '上传录制' }).click();
    await expect.poll(() => uploadCalls).toBe(1);
    await page.getByRole('button', { name: '提交对齐' }).click();
    await expect.poll(() => alignCalls).toBe(1);
    await expect(page.getByText('ASR 已完成', { exact: true }).first()).toBeVisible();
    await expect(page.getByText('ASR 尚未完成', { exact: true })).toHaveCount(0);
  });

  test('提交失败后可以重试且不会重复上传录制文件', async ({ page }) => {
    await routeSession(page);
    let uploadCalls = 0;
    let alignCalls = 0;
    await page.route('**/api/events/media-failed', route => route.fulfill({ json: {
      event: { id: 'media-failed', title: '失败测试事件', status: 'ready', score: 80 },
      articles: [], snapshots: [], jobs: [],
    } }));
    await page.route('**/api/events/media-failed/media', async route => {
      uploadCalls += 1;
      await route.fulfill({ json: { id: 'media-failed-file', event_id: 'media-failed', size: 7 } });
    });
    await page.route('**/api/media/media-failed-file/align', async route => {
      alignCalls += 1;
      await route.fulfill({ status: 500, json: { detail: '固定测试：提交失败' } });
    });

    await page.goto('/events/media-failed');
    await page.getByLabel('录制文件').setInputFiles({ name: 'failed.webm', mimeType: 'audio/webm', buffer: Buffer.from('failed') });
    await page.getByRole('button', { name: '上传录制' }).click();
    await expect.poll(() => uploadCalls).toBe(1);
    await page.getByRole('button', { name: '提交对齐' }).click();
    await expect.poll(() => alignCalls).toBe(1);
    await expect(page.getByText('对齐错误：固定测试：提交失败')).toBeVisible();

    await page.getByRole('button', { name: '提交对齐' }).click();
    await expect.poll(() => alignCalls).toBe(2);
    await expect.poll(() => uploadCalls).toBe(1);
  });
});
