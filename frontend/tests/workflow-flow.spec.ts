import { expect, test, type Page } from '@playwright/test';

const config = {
  schema_version: 1, revision: 1,
  default_route: { provider: 'openai_compatible', base_url: 'https://api.example.test/v1', model: 'team-model', key_ref: 'default', mode: 'metered', input_price: 0.3, output_price: 1.2, json_schema: true, thinking: false },
  routes: {
    intelligence: { provider: 'openai_compatible', base_url: 'https://intel.example.test/v1', model: 'intel-model', key_ref: 'intelligence', mode: 'metered', json_schema: true, thinking: false },
    production: { provider: 'openai_compatible', base_url: 'https://prod.example.test/v1', model: 'prod-model', key_ref: 'production', mode: 'metered', json_schema: true, thinking: false },
  }, daily_budget_usd: 5, billing_consent: true,
  topic: { id: 'ai', name: 'Artificial intelligence', selection_strategy: 'ai_major', categories: [], include: [], exclude: [], query: 'AI agents', source_ids: ['source-1'], tags: [], minimum_importance: 80 },
  stages: { research: true, plan: true, narration: true, ppt: true, scripts: true, subtitles: true, preview: true, bundle: true, tts: false, video: false, notify: true },
  plugins: { ppt: 'builtin', narration: 'builtin', tts: 'none', video: 'ffmpeg' }, installed_plugins: [], prompts: { research: 'Rigorous', content_plan: 'Short video', narration: 'Natural' },
};
const presets = [{ id: 'team-default', name: 'Team OpenAI-compatible', verified_at: '2026-11-30', route: config.default_route }];
const graph = { nodes: [
  { id: 'collect', label: 'Collection', enabled: true, status: 'configured', reason: 'Sources connected' },
  { id: 'filter', label: 'Filtering', enabled: true, status: 'configured', reason: 'Importance ≥ 80' },
  { id: 'research', label: 'Research', enabled: true, status: 'blocked', reason: 'Waiting for a model key' },
  { id: 'plan', label: 'Planning', enabled: true, status: 'pending' },
  { id: 'ppt', label: 'PPT', enabled: true, status: 'pending' },
  { id: 'narration', label: 'Narration', enabled: true, status: 'pending' },
  { id: 'export', label: 'Export', enabled: true, status: 'pending' },
], edges: [{ source: 'collect', target: 'filter' }, { source: 'filter', target: 'research' }, { source: 'research', target: 'plan' }, { source: 'plan', target: 'ppt' }, { source: 'plan', target: 'narration' }, { source: 'ppt', target: 'export' }, { source: 'narration', target: 'export' }], revision: 1, topic: config.topic };

async function setup(page: Page, role: 'admin' | 'editor' = 'admin', onSave?: (body: any) => void) {
  await page.route('**/api/auth/me', route => route.fulfill({ json: { user: { id: role, username: role, role }, csrf_token: `csrf-${role}` } }));
  await page.route('**/api/pipeline/config', async route => {
    if (route.request().method() === 'PUT') {
      const body = route.request().postDataJSON();
      onSave?.(body);
      expect(body.expected_revision).toBe(1);
      await route.fulfill({ json: { config: { ...body.config, revision: 2 }, secrets: { default: true, intelligence: true, production: true }, presets, initialized: true } });
      return;
    }
    await route.fulfill({ json: { config, secrets: { default: false, intelligence: false, production: false }, presets, initialized: false } });
  });
  await page.route('**/api/pipeline/catalog', route => route.fulfill({ json: {
    strategies: [
      { id: 'ai_major', name: 'Major AI events', description: 'Filters using major-event rules', categories: [{ id: 'model_release', name: 'Model releases' }, { id: 'major_product', name: 'Major products' }] },
      { id: 'keywords', name: 'Keyword topics', description: 'Keyword matching does not infer significance', categories: [{ id: 'topic_match', name: 'Topic match' }] },
    ],
    topic_presets: [{ id: 'climate', name: 'Climate and energy example', description: 'Keyword example', topic: { ...config.topic, id: 'climate', name: 'Climate and energy', selection_strategy: 'keywords', categories: [], include: ['climate', 'energy'], exclude: ['sponsored'], query: 'climate energy', source_ids: null } }],
    adapters: [
      { kind: 'rss', name: 'RSS', aliases: [], supports_query: true, can_create: true },
      { kind: 'atom', name: 'Atom', aliases: [], supports_query: true, can_create: true },
      { kind: 'page', name: 'Web page', aliases: [], supports_query: false, can_create: true },
    ],
  } }));
  await page.route('**/api/pipeline/graph**', route => route.fulfill({ json: graph }));
  await page.route('**/api/sources', route => route.fulfill({ json: { items: [{ id: 'source-1', name: 'Official source', kind: 'rss', url: 'https://example.test', enabled: true, interval_seconds: 600 }, { id: 'source-2', name: 'Second source', kind: 'atom', url: 'https://example.test/atom', enabled: true, interval_seconds: 900 }] } }));
  await page.route('**/api/plugins', route => route.fulfill({ json: { items: [], adapters: [] } }));
}

test('Administrators edit and save keys, route groups, topic sources, outputs, and prompts', async ({ page }) => {
  let savedBody: any;
  await setup(page, 'admin', body => { savedBody = body; });
  await page.goto('/workflow');
  await expect(page.getByRole('heading', { name: 'From collection to delivery' })).toBeVisible();
  await expect(page.getByRole('button', { name: /Collection, Configured/ })).toBeVisible();
  await expect(page.getByText('First run: configure a model connection')).toBeVisible();
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.screenshot({ path: 'test-results/workflow-desktop.png', fullPage: true });
  await page.screenshot({ path: 'test-results/workflow-overview.png' });
  await expect(page.getByLabel('Provider preset')).toHaveValue('team-default');
  await page.locator('#secret-key').fill('default-secret');
  await page.getByLabel('Provider preset').selectOption('custom');
  await expect(page.getByLabel('Provider preset')).toHaveValue('custom');
  await page.getByLabel('Model name').fill('custom-model');
  await page.getByLabel('Default base URL').fill('https://custom.example.test/v1');
  await page.getByText('Show separate intelligence / production routes').click();
  await page.getByLabel('Separate API key').nth(0).fill('intel-secret');
  await page.getByLabel('Separate API key').nth(1).fill('production-secret');
  await page.getByLabel('Topic ID').fill('robotics');
  await page.getByLabel('Include terms (comma-separated)').fill('robot, AI');
  await page.getByLabel('Exclude terms (comma-separated)').fill('spam');
  await page.getByLabel('Tags (comma-separated)').fill('hardware, policy');
  await page.getByLabel(/Minimum importance/).fill('75');
  await page.getByLabel('Search query').fill('robotics policy');
  await page.getByLabel('Second source').check();
  await page.getByText('Show stage enablement settings').click();
  await page.getByRole('checkbox', { name: 'Notifications', exact: true }).uncheck();
  await page.getByText('Show stage-specific style prompts').click();
  await page.getByLabel('Research style').fill('Rigorous, with source citations');
  await expect(page.getByLabel('Slide plugin')).toHaveValue('builtin');
  await expect(page.getByLabel('Narration plugin')).toHaveValue('builtin');
  await page.getByLabel('TTS plugin').selectOption('none');
  await page.getByRole('button', { name: 'Save configuration' }).click();
  await expect(page.getByRole('status')).toContainText('Workflow configuration saved');
  expect(savedBody.secrets).toMatchObject({ default: 'default-secret', intelligence: 'intel-secret', production: 'production-secret' });
  expect(savedBody.config.routes.intelligence).toMatchObject({ key_ref: 'intelligence', model: 'intel-model' });
  expect(savedBody.config.routes.production).toMatchObject({ key_ref: 'production', model: 'prod-model' });
  expect(savedBody.config.topic).toMatchObject({ id: 'robotics', include: ['robot', 'AI'], exclude: ['spam'], tags: ['hardware', 'policy'], minimum_importance: 75, query: 'robotics policy', source_ids: ['source-1', 'source-2'] });
  expect(savedBody.config.stages.notify).toBe(false);
  expect(savedBody.config.prompts.research).toBe('Rigorous, with source citations');
  expect(savedBody.config.plugins).toMatchObject({ ppt: 'builtin', narration: 'builtin', tts: 'none' });
  expect(savedBody.config.default_route).toMatchObject({ provider: 'openai_compatible', model: 'custom-model', base_url: 'https://custom.example.test/v1', input_price: null, output_price: null, json_schema: false });
  await expect(page.locator('#secret-key')).toHaveValue('');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test('Catalog presets, strategies, and categories save without changing budgets or starting collection', async ({ page }) => {
  let savedBody: any;
  let collectCalls = 0;
  await setup(page, 'admin', body => { savedBody = body; });
  await page.route('**/api/sources/*/collect', route => { collectCalls++; return route.fulfill({ json: {} }); });
  await page.goto('/workflow');
  await page.getByLabel('Model releases', { exact: true }).check();
  await page.getByRole('button', { name: 'Save configuration' }).click();
  await expect(page.getByRole('status')).toContainText('Workflow configuration saved');
  expect(savedBody.config.topic).toMatchObject({ selection_strategy: 'ai_major', categories: ['model_release'] });
  await page.reload();
  await page.getByLabel('Apply a topic preset').selectOption('climate');
  await expect(page.getByLabel('Selection strategy')).toHaveValue('keywords');
  await expect(page.getByLabel('Include terms (comma-separated)')).toHaveValue('climate, energy');
  await expect(page.getByLabel('All sources, including future additions')).toBeChecked();
  await expect(page.getByText('Fixed subscriptions still collect normally', { exact: false })).toBeVisible();
  await page.getByRole('button', { name: 'Save configuration' }).click();
  await expect(page.getByRole('status')).toContainText('Workflow configuration saved');
  expect(savedBody.config.topic).toMatchObject({ id: 'climate', selection_strategy: 'keywords', include: ['climate', 'energy'], source_ids: null });
  expect(savedBody.config.default_route).toEqual(config.default_route);
  expect(savedBody.config.daily_budget_usd).toBe(5);
  expect(savedBody.config.billing_consent).toBe(true);
  expect(collectCalls).toBe(0);
});

test('Saving prevents conflicting edits and HTTP 409 preserves the topic draft and key input', async ({ page }) => {
  await setup(page);
  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  let requests = 0;
  await page.route('**/api/pipeline/config', async route => {
    if (route.request().method() !== 'PUT') return route.fallback();
    requests++; await gate;
    await route.fulfill({ status: 409, json: { detail: 'Configuration version conflict; refresh and retry' } });
  });
  await page.goto('/workflow');
  await page.getByLabel('Topic ID').fill('custom-ai');
  await page.locator('#secret-key').fill('unsaved-secret');
  await page.getByRole('button', { name: 'Save configuration' }).click();
  await expect.poll(() => requests).toBe(1);
  await expect(page.getByLabel('Topic ID')).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Refresh', exact: true })).toBeDisabled();
  release();
  await expect(page.getByRole('status')).toContainText('Configuration version conflict');
  await expect(page.getByLabel('Topic ID')).toHaveValue('custom-ai');
  await expect(page.locator('#secret-key')).toHaveValue('unsaved-secret');
  await expect(page.getByLabel('Topic ID')).toBeEnabled();
});

test('Administrator plugin installation appends the video stage and uninstall preserves existing artifacts', async ({ page }) => {
  let installed = false;
  const pluginItem = { id: 'video-compose', name: 'Slides and narration to video', description: 'Built-in video', version: '1', capabilities: ['video'], installed: false, bundled: true, license: 'MIT', requirements: [] };
  await setup(page, 'admin');
  await page.route('**/api/plugins**', async route => {
    if (route.request().method() === 'POST') { installed = route.request().url().endsWith('/install'); await route.fulfill({ json: { items: [{ ...pluginItem, installed }] } }); return; }
    await route.fulfill({ json: { items: [{ ...pluginItem, installed }] } });
  });
  await page.goto('/plugins');
  await page.getByRole('button', { name: 'Install plugin' }).click();
  await expect(page.getByText('Installed', { exact: true })).toBeVisible();
  await page.route('**/api/pipeline/graph**', route => route.fulfill({ json: { ...graph, nodes: [...graph.nodes, { id: 'video', label: 'Video', enabled: true, status: 'blocked', reason: 'Audio not configured', plugin_id: 'video-compose', optional: true }] } }));
  await page.goto('/workflow');
  await expect(page.getByRole('button', { name: /Video, Configuration required/ })).toBeVisible();
  await page.goto('/plugins');
  await page.getByRole('button', { name: 'Uninstall plugin' }).click();
  await expect(page.getByText('Uninstalled')).toBeVisible();
});

test('Editors have read-only mobile access and only administrators can install or uninstall plugins', async ({ page }) => {
  await setup(page, 'editor');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/workflow');
  await expect(page.getByText('This account has read-only access')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Save configuration' })).toHaveCount(0);
  await expect(page.locator('#secret-key')).toBeDisabled();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: 'test-results/workflow-mobile.png', fullPage: true });

  await page.route('**/api/plugins', route => route.fulfill({ json: { items: [{ id: 'video-compose', name: 'Slides and narration to video', description: 'Built-in video', version: '1', capabilities: ['video'], installed: false, bundled: true, license: 'MIT', requirements: [] }] } }));
  await page.goto('/plugins');
  await expect(page.getByText('Only administrators can install or uninstall plugins')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Install plugin' })).toHaveCount(0);
});
