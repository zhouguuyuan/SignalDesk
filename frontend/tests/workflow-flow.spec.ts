import { expect, test, type Page } from '@playwright/test';

const config = {
  schema_version: 1, revision: 1,
  default_route: { provider: 'openai_compatible', base_url: 'https://api.example.test/v1', model: 'team-model', key_ref: 'default', mode: 'metered', input_price: 0.3, output_price: 1.2, json_schema: true, thinking: false },
  routes: {
    intelligence: { provider: 'openai_compatible', base_url: 'https://intel.example.test/v1', model: 'intel-model', key_ref: 'intelligence', mode: 'metered', json_schema: true, thinking: false },
    production: { provider: 'openai_compatible', base_url: 'https://prod.example.test/v1', model: 'prod-model', key_ref: 'production', mode: 'metered', json_schema: true, thinking: false },
  }, daily_budget_usd: 5, billing_consent: true,
  topic: { id: 'ai', name: '人工智能', selection_strategy: 'ai_major', categories: [], include: [], exclude: [], query: 'AI agents', source_ids: ['source-1'], tags: [], minimum_importance: 80 },
  stages: { research: true, plan: true, narration: true, ppt: true, scripts: true, subtitles: true, preview: true, bundle: true, tts: false, video: false, notify: true },
  plugins: { ppt: 'builtin', narration: 'builtin', tts: 'none', video: 'ffmpeg' }, installed_plugins: [], prompts: { research: '严谨', content_plan: '短视频', narration: '自然' },
};
const presets = [{ id: 'team-default', name: '团队 OpenAI-compatible', verified_at: '2026-11-30', route: config.default_route }];
const graph = { nodes: [
  { id: 'collect', label: '采集', enabled: true, status: 'configured', reason: '已连接来源' },
  { id: 'filter', label: '筛选', enabled: true, status: 'configured', reason: '重要性 ≥ 80' },
  { id: 'research', label: '研究', enabled: true, status: 'blocked', reason: '等待模型密钥' },
  { id: 'plan', label: '计划', enabled: true, status: 'pending' },
  { id: 'ppt', label: 'PPT', enabled: true, status: 'pending' },
  { id: 'narration', label: '口播', enabled: true, status: 'pending' },
  { id: 'export', label: '导出', enabled: true, status: 'pending' },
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
      { id: 'ai_major', name: 'AI 重大事件', description: '按重大事件规则筛选', categories: [{ id: 'model_release', name: '模型发布' }, { id: 'major_product', name: '重大产品' }] },
      { id: 'keywords', name: '关键词主题', description: '关键词匹配不推断重要性', categories: [{ id: 'topic_match', name: '主题匹配' }] },
    ],
    topic_presets: [{ id: 'climate', name: '气候与能源示例', description: '关键词示例', topic: { ...config.topic, id: 'climate', name: '气候与能源', selection_strategy: 'keywords', categories: [], include: ['climate', 'energy'], exclude: ['sponsored'], query: 'climate energy', source_ids: null } }],
    adapters: [
      { kind: 'rss', name: 'RSS', aliases: [], supports_query: true, can_create: true },
      { kind: 'atom', name: 'Atom', aliases: [], supports_query: true, can_create: true },
      { kind: 'page', name: '网页', aliases: [], supports_query: false, can_create: true },
    ],
  } }));
  await page.route('**/api/pipeline/graph**', route => route.fulfill({ json: graph }));
  await page.route('**/api/sources', route => route.fulfill({ json: { items: [{ id: 'source-1', name: '官方来源', kind: 'rss', url: 'https://example.test', enabled: true, interval_seconds: 600 }, { id: 'source-2', name: '第二来源', kind: 'atom', url: 'https://example.test/atom', enabled: true, interval_seconds: 900 }] } }));
  await page.route('**/api/plugins', route => route.fulfill({ json: { items: [], adapters: [] } }));
}

test('管理员实际编辑密钥、分组路由、主题来源、输出和提示词并保存', async ({ page }) => {
  let savedBody: any;
  await setup(page, 'admin', body => { savedBody = body; });
  await page.goto('/workflow');
  await expect(page.getByRole('heading', { name: '从采集到交付' })).toBeVisible();
  await expect(page.getByRole('button', { name: /采集，已配置/ })).toBeVisible();
  await expect(page.getByText('首次使用：先配置模型连接')).toBeVisible();
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.screenshot({ path: 'test-results/workflow-desktop.png', fullPage: true });
  await page.screenshot({ path: 'test-results/workflow-overview.png' });
  await expect(page.getByLabel('供应商预设')).toHaveValue('team-default');
  await page.locator('#secret-key').fill('default-secret');
  await page.getByLabel('供应商预设').selectOption('custom');
  await expect(page.getByLabel('供应商预设')).toHaveValue('custom');
  await page.getByLabel('模型名称').fill('custom-model');
  await page.getByLabel('默认 Base URL').fill('https://custom.example.test/v1');
  await page.getByText('展开信息处理 / 内容生产独立路由').click();
  await page.getByLabel('独立 API 密钥').nth(0).fill('intel-secret');
  await page.getByLabel('独立 API 密钥').nth(1).fill('production-secret');
  await page.getByLabel('主题 ID').fill('robotics');
  await page.getByLabel('包含词（逗号分隔）').fill('robot, AI');
  await page.getByLabel('排除词（逗号分隔）').fill('spam');
  await page.getByLabel('标签（逗号分隔）').fill('hardware, policy');
  await page.getByLabel(/最低重要性/).fill('75');
  await page.getByLabel('检索表达式').fill('robotics policy');
  await page.getByLabel('第二来源').check();
  await page.getByText('展开阶段启停设置').click();
  await page.getByRole('checkbox', { name: '通知', exact: true }).uncheck();
  await page.getByText('展开阶段风格提示词').click();
  await page.getByLabel('研究风格').fill('严谨并标注来源');
  await expect(page.getByLabel('PPT 插件')).toHaveValue('builtin');
  await expect(page.getByLabel('口播插件')).toHaveValue('builtin');
  await page.getByLabel('TTS 插件').selectOption('none');
  await page.getByRole('button', { name: '保存配置' }).click();
  await expect(page.getByRole('status')).toContainText('工作流配置已保存');
  expect(savedBody.secrets).toMatchObject({ default: 'default-secret', intelligence: 'intel-secret', production: 'production-secret' });
  expect(savedBody.config.routes.intelligence).toMatchObject({ key_ref: 'intelligence', model: 'intel-model' });
  expect(savedBody.config.routes.production).toMatchObject({ key_ref: 'production', model: 'prod-model' });
  expect(savedBody.config.topic).toMatchObject({ id: 'robotics', include: ['robot', 'AI'], exclude: ['spam'], tags: ['hardware', 'policy'], minimum_importance: 75, query: 'robotics policy', source_ids: ['source-1', 'source-2'] });
  expect(savedBody.config.stages.notify).toBe(false);
  expect(savedBody.config.prompts.research).toBe('严谨并标注来源');
  expect(savedBody.config.plugins).toMatchObject({ ppt: 'builtin', narration: 'builtin', tts: 'none' });
  expect(savedBody.config.default_route).toMatchObject({ provider: 'openai_compatible', model: 'custom-model', base_url: 'https://custom.example.test/v1', input_price: null, output_price: null, json_schema: false });
  await expect(page.locator('#secret-key')).toHaveValue('');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test('catalog 预设、策略和类别实际保存且不改变预算或触发采集', async ({ page }) => {
  let savedBody: any;
  let collectCalls = 0;
  await setup(page, 'admin', body => { savedBody = body; });
  await page.route('**/api/sources/*/collect', route => { collectCalls++; return route.fulfill({ json: {} }); });
  await page.goto('/workflow');
  await page.getByLabel('模型发布', { exact: true }).check();
  await page.getByRole('button', { name: '保存配置' }).click();
  await expect(page.getByRole('status')).toContainText('工作流配置已保存');
  expect(savedBody.config.topic).toMatchObject({ selection_strategy: 'ai_major', categories: ['model_release'] });
  await page.reload();
  await page.getByLabel('应用主题预设').selectOption('climate');
  await expect(page.getByLabel('选择策略')).toHaveValue('keywords');
  await expect(page.getByLabel('包含词（逗号分隔）')).toHaveValue('climate, energy');
  await expect(page.getByLabel('所有来源（含今后新增来源）')).toBeChecked();
  await expect(page.getByText('固定订阅仍正常采集', { exact: false })).toBeVisible();
  await page.getByRole('button', { name: '保存配置' }).click();
  await expect(page.getByRole('status')).toContainText('工作流配置已保存');
  expect(savedBody.config.topic).toMatchObject({ id: 'climate', selection_strategy: 'keywords', include: ['climate', 'energy'], source_ids: null });
  expect(savedBody.config.default_route).toEqual(config.default_route);
  expect(savedBody.config.daily_budget_usd).toBe(5);
  expect(savedBody.config.billing_consent).toBe(true);
  expect(collectCalls).toBe(0);
});

test('保存中阻止覆盖编辑，409 后保留主题草稿和密钥输入', async ({ page }) => {
  await setup(page);
  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  let requests = 0;
  await page.route('**/api/pipeline/config', async route => {
    if (route.request().method() !== 'PUT') return route.fallback();
    requests++; await gate;
    await route.fulfill({ status: 409, json: { detail: '配置版本冲突，请刷新后重试' } });
  });
  await page.goto('/workflow');
  await page.getByLabel('主题 ID').fill('custom-ai');
  await page.locator('#secret-key').fill('unsaved-secret');
  await page.getByRole('button', { name: '保存配置' }).click();
  await expect.poll(() => requests).toBe(1);
  await expect(page.getByLabel('主题 ID')).toBeDisabled();
  await expect(page.getByRole('button', { name: '刷新', exact: true })).toBeDisabled();
  release();
  await expect(page.getByRole('status')).toContainText('配置版本冲突');
  await expect(page.getByLabel('主题 ID')).toHaveValue('custom-ai');
  await expect(page.locator('#secret-key')).toHaveValue('unsaved-secret');
  await expect(page.getByLabel('主题 ID')).toBeEnabled();
});

test('管理员安装插件后工作流出现视频链尾并可卸载保留旧工件', async ({ page }) => {
  let installed = false;
  const pluginItem = { id: 'video-compose', name: 'PPT＋口播合成视频', description: '内置视频', version: '1', capabilities: ['video'], installed: false, bundled: true, license: 'MIT', requirements: [] };
  await setup(page, 'admin');
  await page.route('**/api/plugins**', async route => {
    if (route.request().method() === 'POST') { installed = route.request().url().endsWith('/install'); await route.fulfill({ json: { items: [{ ...pluginItem, installed }] } }); return; }
    await route.fulfill({ json: { items: [{ ...pluginItem, installed }] } });
  });
  await page.goto('/plugins');
  await page.getByRole('button', { name: '安装插件' }).click();
  await expect(page.getByText('已安装', { exact: true })).toBeVisible();
  await page.route('**/api/pipeline/graph**', route => route.fulfill({ json: { ...graph, nodes: [...graph.nodes, { id: 'video', label: '视频', enabled: true, status: 'blocked', reason: '待配置音频', plugin_id: 'video-compose', optional: true }] } }));
  await page.goto('/workflow');
  await expect(page.getByRole('button', { name: /视频，配置阻塞/ })).toBeVisible();
  await page.goto('/plugins');
  await page.getByRole('button', { name: '卸载插件' }).click();
  await expect(page.getByText('已卸载')).toBeVisible();
});

test('编辑成员在移动端只读且插件安装卸载仅管理员可见', async ({ page }) => {
  await setup(page, 'editor');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/workflow');
  await expect(page.getByText('当前账号为只读成员')).toBeVisible();
  await expect(page.getByRole('button', { name: '保存配置' })).toHaveCount(0);
  await expect(page.locator('#secret-key')).toBeDisabled();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: 'test-results/workflow-mobile.png', fullPage: true });

  await page.route('**/api/plugins', route => route.fulfill({ json: { items: [{ id: 'video-compose', name: 'PPT＋口播合成视频', description: '内置视频', version: '1', capabilities: ['video'], installed: false, bundled: true, license: 'MIT', requirements: [] }] } }));
  await page.goto('/plugins');
  await expect(page.getByText('安装和卸载仅限管理员')).toBeVisible();
  await expect(page.getByRole('button', { name: '安装插件' })).toHaveCount(0);
});
