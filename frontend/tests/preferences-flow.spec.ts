import { expect, test, type Page } from '@playwright/test';

const tags = {
  items: [
    { id: 'tag-ai', slug: 'ai-agents', name: 'AI Agent', description: '智能体与自动化', aliases: ['agents'], base_weight: 1, blocked: false, is_system: false, weight: 1.2, positive: 2, negative: 1 },
    { id: 'tag-policy', slug: 'policy', name: '政策', description: '监管与政策', aliases: [], base_weight: 1, blocked: false, is_system: true, weight: 0.8, positive: 0, negative: 0 },
  ],
  preferences: { enabled: true, threshold: 0.85, exploration_rate: 0.1 },
};

async function routeCommon(page: Page, role: 'admin' | 'editor' | 'viewer' = 'admin') {
  await page.route('**/api/auth/me', route => route.fulfill({ json: { user: { id: role, username: role, role }, csrf_token: `csrf-${role}` } }));
  await page.route('**/api/sources', route => route.fulfill({ json: { items: [] } }));
  await page.route('**/api/settings', route => route.fulfill({ json: { role, scoring: {}, scoring_config: { preferences: tags.preferences }, providers: {}, budget: {} } }));
  await page.route('**/api/tags', route => route.fulfill({ json: tags }));
}

test('管理员可维护标签表并在移动宽度查看权限控件', async ({ page }) => {
  await routeCommon(page, 'admin');
  let created = 0;
  await page.route('**/api/tags', async route => {
    if (route.request().method() === 'POST') {
      created += 1;
      expect(route.request().postDataJSON()).toMatchObject({ slug: 'robotics', name: '机器人', base_weight: 0 });
      await route.fulfill({ json: { ...tags.items[0], id: 'tag-robotics', slug: 'robotics', name: '机器人' } });
      return;
    }
    await route.fulfill({ json: tags });
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/settings');
  await page.getByRole('button', { name: '兴趣标签' }).click();
  await expect(page.getByText('AI Agent', { exact: true })).toBeVisible();
  await expect(page.getByText('团队赞 2 / 踩 1')).toBeVisible();
  await page.getByLabel('名称', { exact: true }).fill('机器人');
  await page.getByLabel('Slug', { exact: true }).fill('robotics');
  await page.getByLabel('基础权重', { exact: true }).fill('0');
  await expect(page.getByLabel('政策别名')).toBeDisabled();
  await expect(page.getByLabel('政策基础权重')).toBeDisabled();
  await expect(page.getByLabel('政策屏蔽')).toBeDisabled();
  await page.getByRole('button', { name: '创建标签' }).click();
  await expect.poll(() => created).toBe(1);
  await expect(page.getByRole('status')).toContainText('标签已创建');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test('事件反馈支持团队计数刷新和撤销，编辑成员只能查看标签', async ({ page }) => {
  await routeCommon(page, 'editor');
  let feedback = { likes: 2, dislikes: 1 };
  let myFeedback: -1 | 0 | 1 = 0;
  await page.route('**/api/events/interest-fixture', async route => {
    await route.fulfill({ json: { event: { id: 'interest-fixture', title: '团队兴趣测试事件', status: 'candidate', score: 80, tags: [tags.items[0]], interest_score: 1.2, interest_allowed: true, interest_reason: 'AI Agent 标签获得团队点赞', exploring: false, my_feedback: myFeedback, feedback }, articles: [], snapshots: [], jobs: [] } });
  });
  await page.route('**/api/events/interest-fixture/feedback', async route => {
    const value = route.request().postDataJSON().value as -1 | 0 | 1;
    myFeedback = value;
    feedback = { likes: value === 1 ? 3 : 2, dislikes: value === -1 ? 2 : 1 };
    await route.fulfill({ json: { my_feedback: myFeedback, feedback, interest_score: value === 1 ? 1.4 : 1.2, interest_allowed: true, interest_reason: 'AI Agent 标签获得团队点赞' } });
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/events/interest-fixture');
  await expect(page.getByText('所有成员共享')).toBeVisible();
  const likeButton = page.getByRole('button', { name: '点赞' });
  await expect(likeButton).toContainText('点赞 2');
  await likeButton.click();
  await expect(page.getByRole('button', { name: '点赞' })).toContainText('点赞 3');
  await page.getByRole('button', { name: '撤销点赞' }).click();
  await expect(page.getByRole('button', { name: '点赞' })).toContainText('点赞 2');
  await page.goto('/settings');
  await page.getByRole('button', { name: '兴趣标签' }).click();
  await expect(page.getByText('只读')).toBeVisible();
  await expect(page.getByRole('button', { name: '创建标签' })).toHaveCount(0);
});

test('未分类事件排除系统标签并提示先补标签，viewer不能修改标签', async ({ page }) => {
  await routeCommon(page, 'viewer');
  await page.route('**/api/events/unclassified-fixture', async route => {
    await route.fulfill({ json: { event: { id: 'unclassified-fixture', title: '待分类事件', status: 'candidate', score: 60, tags: [{ id: 'tag-unknown', slug: 'unknown', name: '未知', weight: 0, blocked: false }], feedback: { likes: 0, dislikes: 0 } }, articles: [], snapshots: [], jobs: [] } });
  });
  await page.goto('/events/unclassified-fixture');
  await expect(page.getByText('未分类：请先补标签，也可先存票再归因。')).toBeVisible();
  await expect(page.getByText('政策', { exact: true })).toHaveCount(0);
  await expect(page.getByLabel('AI Agent')).toBeDisabled();
  await expect(page.getByRole('button', { name: '保存标签更正' })).toBeDisabled();

  await page.goto('/settings');
  await page.getByRole('button', { name: '兴趣标签' }).click();
  await expect(page.getByRole('checkbox', { name: /启用兴趣筛选/ })).toBeDisabled();
});

test('未分类事件保存空选择交给API归入unknown', async ({ page }) => {
  await routeCommon(page, 'editor');
  let savedTagIds: string[] | undefined;
  await page.route('**/api/events/unclassified-save-fixture', async route => {
    await route.fulfill({ json: { event: { id: 'unclassified-save-fixture', title: '待分类事件', status: 'candidate', score: 60, tags: [{ id: 'tag-unknown', slug: 'unknown', name: '未知', weight: 0, blocked: false }], feedback: { likes: 0, dislikes: 0 } }, articles: [], snapshots: [], jobs: [] } });
  });
  await page.route('**/api/events/unclassified-save-fixture/tags', async route => {
    savedTagIds = route.request().postDataJSON().tag_ids;
    await route.fulfill({ json: { tags: [{ id: 'tag-unknown', slug: 'unknown', name: '未知', weight: 0, blocked: false }] } });
  });
  await page.goto('/events/unclassified-save-fixture');
  await page.getByRole('button', { name: '保存标签更正' }).click();
  await expect.poll(() => savedTagIds).toEqual([]);
});
