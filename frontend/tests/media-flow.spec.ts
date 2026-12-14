import { expect, test, type Page } from '@playwright/test';

const user = { user: { id: 'media-user', username: 'Test editor', role: 'editor' }, csrf_token: 'media-test-csrf' };

async function routeSession(page: Page) {
  await page.route('**/api/auth/me', route => route.fulfill({ json: user }));
}

test.describe('recording upload and alignment flow', () => {
  test('Uploads use multipart and CSRF, and blocked tasks retry through the jobs retry route', async ({ page }) => {
    await routeSession(page);
    let uploadCalls = 0;
    let alignCalls = 0;
    let retryCalls = 0;
    await page.route('**/api/events/media-fixture', route => route.fulfill({ json: {
      event: { id: 'media-fixture', title: 'Recording test event', status: 'ready', score: 80 },
      articles: [], snapshots: [], jobs: retryCalls ? [{ id: 'align-fixture', kind: 'align', status: 'queued', attempts: 2 }] : alignCalls ? [{ id: 'align-fixture', kind: 'align', status: 'blocked', error: 'Fixture: ASR not configured' }] : [],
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
    await page.getByLabel('Recording file').setInputFiles(file);
    await expect.poll(() => uploadCalls).toBe(0);
    await page.getByRole('button', { name: 'Upload recording' }).click();
    await expect.poll(() => uploadCalls).toBe(1);
    await expect(page.getByText(/Recording uploaded/)).toBeVisible();
    await expect(page.getByText('Alignment has not been submitted.')).toBeVisible();
    await expect.poll(() => alignCalls).toBe(0);

    await page.getByRole('button', { name: 'Submit alignment' }).click();
    await expect.poll(() => alignCalls).toBe(1);
    await expect(page.getByText('Configuration required', { exact: true })).toBeVisible();
    await expect(page.getByText('Configure before retrying')).toBeVisible();
    await expect(page.getByText('Alignment error: Fixture: ASR not configured')).toBeVisible();

    await page.getByRole('button', { name: 'Retry alignment' }).click();
    await expect.poll(() => retryCalls).toBe(1);
    await expect.poll(() => uploadCalls).toBe(1);
    await expect(page.locator('.status-badge.status-queued')).toHaveText('Queued');
  });

  test('Refresh keeps an existing blocked task, and a newly selected file never inherits it', async ({ page }) => {
    await routeSession(page);
    await page.route('**/api/events/media-refresh', route => route.fulfill({ json: {
      event: { id: 'media-refresh', title: 'Refresh test event', status: 'ready', score: 80 },
      articles: [], snapshots: [], jobs: [{ id: 'align-refresh', kind: 'align', status: 'blocked', error: 'Fixture: configuration required' }],
    } }));

    await page.goto('/events/media-refresh');
    await expect(page.getByText('Configuration required', { exact: true })).toBeVisible();
    await expect(page.getByText('An alignment task already exists')).toBeVisible();

    await page.getByLabel('Recording file').setInputFiles({ name: 'replacement.webm', mimeType: 'audio/webm', buffer: Buffer.from('replacement') });
    await expect(page.getByText('An alignment task already exists')).not.toBeVisible();
    await expect(page.getByRole('button', { name: 'Upload recording' })).toBeEnabled();
    // The new file is not uploaded yet, so alignment must not reuse the old media_id.
    await expect(page.getByRole('button', { name: 'Submit alignment' })).toBeDisabled();
  });

  test('A succeeded task shows ASR complete rather than incomplete', async ({ page }) => {
    await routeSession(page);
    let uploadCalls = 0;
    let alignCalls = 0;
    await page.route('**/api/events/media-success', route => route.fulfill({ json: {
      event: { id: 'media-success', title: 'Completed test event', status: 'ready', score: 80 },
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
    await page.getByLabel('Recording file').setInputFiles({ name: 'finished.webm', mimeType: 'audio/webm', buffer: Buffer.from('finished') });
    await page.getByRole('button', { name: 'Upload recording' }).click();
    await expect.poll(() => uploadCalls).toBe(1);
    await page.getByRole('button', { name: 'Submit alignment' }).click();
    await expect.poll(() => alignCalls).toBe(1);
    await expect(page.getByText('ASR complete', { exact: true }).first()).toBeVisible();
    await expect(page.getByText('ASR not yet complete', { exact: true })).toHaveCount(0);
  });

  test('A failed submission can be retried without uploading the recording again', async ({ page }) => {
    await routeSession(page);
    let uploadCalls = 0;
    let alignCalls = 0;
    await page.route('**/api/events/media-failed', route => route.fulfill({ json: {
      event: { id: 'media-failed', title: 'Failed test event', status: 'ready', score: 80 },
      articles: [], snapshots: [], jobs: [],
    } }));
    await page.route('**/api/events/media-failed/media', async route => {
      uploadCalls += 1;
      await route.fulfill({ json: { id: 'media-failed-file', event_id: 'media-failed', size: 7 } });
    });
    await page.route('**/api/media/media-failed-file/align', async route => {
      alignCalls += 1;
      await route.fulfill({ status: 500, json: { detail: 'Fixture: submission failed' } });
    });

    await page.goto('/events/media-failed');
    await page.getByLabel('Recording file').setInputFiles({ name: 'failed.webm', mimeType: 'audio/webm', buffer: Buffer.from('failed') });
    await page.getByRole('button', { name: 'Upload recording' }).click();
    await expect.poll(() => uploadCalls).toBe(1);
    await page.getByRole('button', { name: 'Submit alignment' }).click();
    await expect.poll(() => alignCalls).toBe(1);
    await expect(page.getByText('Alignment error: Fixture: submission failed')).toBeVisible();

    await page.getByRole('button', { name: 'Submit alignment' }).click();
    await expect.poll(() => alignCalls).toBe(2);
    await expect.poll(() => uploadCalls).toBe(1);
  });
});
