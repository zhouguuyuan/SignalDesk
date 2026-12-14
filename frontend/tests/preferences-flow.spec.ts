import { expect, test, type Page } from '@playwright/test';

const tags = {
  items: [
    { id: 'tag-ai', slug: 'ai-agents', name: 'AI Agent', description: 'Agents and automation', aliases: ['agents'], base_weight: 1, blocked: false, is_system: false, weight: 1.2, positive: 2, negative: 1 },
    { id: 'tag-policy', slug: 'policy', name: 'Policy', description: 'Regulation and policy', aliases: [], base_weight: 1, blocked: false, is_system: true, weight: 0.8, positive: 0, negative: 0 },
  ],
  preferences: { enabled: true, threshold: 0.85, exploration_rate: 0.1 },
};

async function routeCommon(page: Page, role: 'admin' | 'editor' | 'viewer' = 'admin') {
  await page.route('**/api/auth/me', route => route.fulfill({ json: { user: { id: role, username: role, role }, csrf_token: `csrf-${role}` } }));
  await page.route('**/api/sources', route => route.fulfill({ json: { items: [] } }));
  await page.route('**/api/settings', route => route.fulfill({ json: { role, scoring: {}, scoring_config: { preferences: tags.preferences }, providers: {}, budget: {} } }));
  await page.route('**/api/tags', route => route.fulfill({ json: tags }));
}

test('Administrators maintain tags and see permission controls at mobile width', async ({ page }) => {
  await routeCommon(page, 'admin');
  let created = 0;
  await page.route('**/api/tags', async route => {
    if (route.request().method() === 'POST') {
      created += 1;
      expect(route.request().postDataJSON()).toMatchObject({ slug: 'robotics', name: 'Robotics', base_weight: 0 });
      await route.fulfill({ json: { ...tags.items[0], id: 'tag-robotics', slug: 'robotics', name: 'Robotics' } });
      return;
    }
    await route.fulfill({ json: tags });
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/settings');
  await page.getByRole('button', { name: 'Interest tags' }).click();
  await expect(page.getByText('AI Agent', { exact: true })).toBeVisible();
  await expect(page.getByText('Team upvotes 2 / downvotes 1')).toBeVisible();
  await page.getByLabel('Name', { exact: true }).fill('Robotics');
  await page.getByLabel('Slug', { exact: true }).fill('robotics');
  await page.getByLabel('Base weight', { exact: true }).fill('0');
  await expect(page.getByLabel('Policy aliases')).toBeDisabled();
  await expect(page.getByLabel('Policy base weight')).toBeDisabled();
  await expect(page.getByLabel('Block Policy')).toBeDisabled();
  await page.getByRole('button', { name: 'Create tag' }).click();
  await expect.poll(() => created).toBe(1);
  await expect(page.getByRole('status')).toContainText('Tag created.');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test('Event feedback refreshes team counts and can be withdrawn; editors can only view tags', async ({ page }) => {
  await routeCommon(page, 'editor');
  let feedback = { likes: 2, dislikes: 1 };
  let myFeedback: -1 | 0 | 1 = 0;
  await page.route('**/api/events/interest-fixture', async route => {
    await route.fulfill({ json: { event: { id: 'interest-fixture', title: 'Team interest test event', status: 'candidate', score: 80, tags: [tags.items[0]], interest_score: 1.2, interest_allowed: true, interest_reason: 'The AI Agent tag received a team upvote', exploring: false, my_feedback: myFeedback, feedback }, articles: [], snapshots: [], jobs: [] } });
  });
  await page.route('**/api/events/interest-fixture/feedback', async route => {
    const value = route.request().postDataJSON().value as -1 | 0 | 1;
    myFeedback = value;
    feedback = { likes: value === 1 ? 3 : 2, dislikes: value === -1 ? 2 : 1 };
    await route.fulfill({ json: { my_feedback: myFeedback, feedback, interest_score: value === 1 ? 1.4 : 1.2, interest_allowed: true, interest_reason: 'The AI Agent tag received a team upvote' } });
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/events/interest-fixture');
  await expect(page.getByText('Shared by all members')).toBeVisible();
  const likeButton = page.getByRole('button', { name: 'Upvote' });
  await expect(likeButton).toContainText('Upvote 2');
  await likeButton.click();
  await expect(page.getByRole('button', { name: 'Upvote' })).toContainText('Upvote 3');
  await page.getByRole('button', { name: 'Remove upvote' }).click();
  await expect(page.getByRole('button', { name: 'Upvote' })).toContainText('Upvote 2');
  await page.goto('/settings');
  await page.getByRole('button', { name: 'Interest tags' }).click();
  await expect(page.getByText('Read-only')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Create tag' })).toHaveCount(0);
});

test('Unclassified events exclude system tags and ask for tags first; viewers cannot edit tags', async ({ page }) => {
  await routeCommon(page, 'viewer');
  await page.route('**/api/events/unclassified-fixture', async route => {
    await route.fulfill({ json: { event: { id: 'unclassified-fixture', title: 'Unclassified event', status: 'candidate', score: 60, tags: [{ id: 'tag-unknown', slug: 'unknown', name: 'Unknown', weight: 0, blocked: false }], feedback: { likes: 0, dislikes: 0 } }, articles: [], snapshots: [], jobs: [] } });
  });
  await page.goto('/events/unclassified-fixture');
  await expect(page.getByText('Unclassified: add tags first, or save feedback now and attribute it later.')).toBeVisible();
  await expect(page.getByText('Policy', { exact: true })).toHaveCount(0);
  await expect(page.getByLabel('AI Agent')).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Save tag corrections' })).toBeDisabled();

  await page.goto('/settings');
  await page.getByRole('button', { name: 'Interest tags' }).click();
  await expect(page.getByRole('checkbox', { name: /Enable interest filtering/ })).toBeDisabled();
});

test('Saving an empty selection on an unclassified event lets the API assign unknown', async ({ page }) => {
  await routeCommon(page, 'editor');
  let savedTagIds: string[] | undefined;
  await page.route('**/api/events/unclassified-save-fixture', async route => {
    await route.fulfill({ json: { event: { id: 'unclassified-save-fixture', title: 'Unclassified event', status: 'candidate', score: 60, tags: [{ id: 'tag-unknown', slug: 'unknown', name: 'Unknown', weight: 0, blocked: false }], feedback: { likes: 0, dislikes: 0 } }, articles: [], snapshots: [], jobs: [] } });
  });
  await page.route('**/api/events/unclassified-save-fixture/tags', async route => {
    savedTagIds = route.request().postDataJSON().tag_ids;
    await route.fulfill({ json: { tags: [{ id: 'tag-unknown', slug: 'unknown', name: 'Unknown', weight: 0, blocked: false }] } });
  });
  await page.goto('/events/unclassified-save-fixture');
  await page.getByRole('button', { name: 'Save tag corrections' }).click();
  await expect.poll(() => savedTagIds).toEqual([]);
});
