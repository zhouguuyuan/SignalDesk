import type { ApiErrorShape, Analytics, AuthOptions, ContentPlan, EventDetail, EventFeedbackSummary, EventItem, EventTagSummary, Job, PipelineConfigResponse, PipelineGraph, PluginItem, PluginsResponse, Publication, Settings, Source, Tag, TagPreference, User } from './types';

let csrfToken: string | null = null;

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set('Accept', 'application/json');
  if (init.body && !(typeof FormData !== 'undefined' && init.body instanceof FormData) && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json');
  if (init.method && init.method !== 'GET' && csrfToken) headers.set('X-CSRF-Token', csrfToken);
  try {
    const response = await fetch(path, { ...init, headers, credentials: 'include', cache: 'no-store' });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      const raw: unknown = (payload as ApiErrorShape).detail || (payload as ApiErrorShape).message;
      const detail = typeof raw === 'string' ? raw : Array.isArray(raw)
        ? raw.map(item => item && typeof item === 'object' && 'msg' in item ? String(item.msg) : '输入格式错误').join('；')
        : `请求失败（${response.status}）`;
      throw new ApiError(detail, response.status);
    }
    return payload as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError('无法连接 SignalDesk API，请检查服务是否运行。', 0);
  }
}

export const api = {
  authOptions: () => request<AuthOptions>('/api/auth/options'),
  login: async (username: string, password: string) => {
    const data = await request<{ user: User; csrf_token: string }>('/api/auth/login', { method: 'POST', body: JSON.stringify({ username, password }) });
    csrfToken = data.csrf_token;
    return data.user;
  },
  register: async (username: string, password: string, registration_key: string) => {
    const data = await request<{ user: User; csrf_token: string }>('/api/auth/register', { method: 'POST', body: JSON.stringify({ username, password, registration_key }) });
    csrfToken = data.csrf_token;
    return data.user;
  },
  enterWithKey: async (key: string) => {
    const data = await request<{ user: User; csrf_token: string }>('/api/auth/key', { method: 'POST', body: JSON.stringify({ key }) });
    csrfToken = data.csrf_token;
    return data.user;
  },
  me: async () => {
    const data = await request<{ user: User; csrf_token: string }>('/api/auth/me');
    csrfToken = data.csrf_token;
    return data.user;
  },
  logout: async () => { await request('/api/auth/logout', { method: 'POST' }); csrfToken = null; },
  events: (query = '') => request<{ items: EventItem[]; total: number }>(`/api/events${query ? `?${query}` : ''}`),
  event: (id: string) => request<EventDetail>(`/api/events/${encodeURIComponent(id)}`),
  tags: () => request<{ items: Tag[]; preferences: TagPreference }>('/api/tags'),
  createTag: (body: { slug: string; name: string; description: string; aliases: string[]; base_weight: number; blocked: boolean }) => request<Tag>('/api/tags', { method: 'POST', body: JSON.stringify(body) }),
  updateTag: (id: string, body: Partial<{ name: string; description: string; aliases: string[]; base_weight: number; blocked: boolean }>) => request<Tag>(`/api/tags/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(body) }),
  feedback: (id: string, value: -1 | 0 | 1) => request<EventFeedbackSummary>(`/api/events/${encodeURIComponent(id)}/feedback`, { method: 'PUT', body: JSON.stringify({ value }) }),
  updateEventTags: (id: string, tag_ids: string[]) => request<EventTagSummary>(`/api/events/${encodeURIComponent(id)}/tags`, { method: 'PUT', body: JSON.stringify({ tag_ids }) }),
  updatePreferences: (preferences: TagPreference) => request<TagPreference>('/api/settings/preferences', { method: 'PATCH', body: JSON.stringify(preferences) }),
  uploadMedia: (eventId: string, file: File) => {
    const body = new FormData();
    body.append('file', file, file.name);
    return request<{ id: string; event_id: string; size: number }>(`/api/events/${encodeURIComponent(eventId)}/media`, { method: 'POST', body });
  },
  alignMedia: (mediaId: string) => request<{ job_id: string; status: string }>(`/api/media/${encodeURIComponent(mediaId)}/align`, { method: 'POST' }),
  claim: (id: string) => request<{ event_id: string; job_id: string; status: string }>(`/api/events/${encodeURIComponent(id)}/claim`, { method: 'POST' }),
  decision: (id: string, action: 'observe' | 'ignore') => request(`/api/events/${encodeURIComponent(id)}/decision`, { method: 'POST', body: JSON.stringify({ action }) }),
  research: (id: string) => request(`/api/events/${encodeURIComponent(id)}/research`, { method: 'POST' }),
  jobs: () => request<{ items: Job[]; total?: number }>('/api/jobs'),
  retryJob: (id: string) => request(`/api/jobs/${encodeURIComponent(id)}/retry`, { method: 'POST' }),
  savePlan: (projectId: string, expected_version: number, plan: ContentPlan) => request<{ version: number; plan: ContentPlan }>(`/api/projects/${encodeURIComponent(projectId)}/plan`, { method: 'PATCH', body: JSON.stringify({ expected_version, plan }) }),
  regenerate: (projectId: string, body: { expected_version: number; variant: string; scene_id: string; instruction: string }) => request(`/api/projects/${encodeURIComponent(projectId)}/regenerate`, { method: 'POST', body: JSON.stringify(body) }),
  render: (projectId: string, expected_version: number, options: { audio_media_id?: string } = {}) => request<{ version?: number; job_id?: string; status?: string }>(`/api/projects/${encodeURIComponent(projectId)}/render`, { method: 'POST', body: JSON.stringify({ expected_version, ...options }) }),
  sources: () => request<{ items: Source[] }>('/api/sources'),
  createSource: (body: { name: string; url: string; kind: 'rss' | 'atom' | 'sitemap' | 'page'; official: boolean; allow_http: boolean; interval_seconds: number }) => request<Source>('/api/sources', { method: 'POST', body: JSON.stringify(body) }),
  collectSource: (id: string) => request(`/api/sources/${encodeURIComponent(id)}/collect`, { method: 'POST' }),
  updateSource: (id: string, body: { enabled?: boolean; interval_seconds?: number }) => request(`/api/sources/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(body) }),
  settings: () => request<Settings>('/api/settings'),
  updateScoring: (scoring: Record<string, number>) => request('/api/settings/scoring', { method: 'PATCH', body: JSON.stringify({ weights: scoring }) }),
  publications: () => request<{ items: Publication[] }>('/api/publications'),
  createPublication: (body: Record<string, unknown>) => request<{ id: string }>('/api/publications', { method: 'POST', body: JSON.stringify(body) }),
  addMetrics: (id: string, body: Record<string, unknown>) => request(`/api/publications/${encodeURIComponent(id)}/metrics`, { method: 'POST', body: JSON.stringify(body) }),
  analytics: () => request<Analytics>('/api/analytics'),
  pipelineConfig: () => request<PipelineConfigResponse>('/api/pipeline/config'),
  updatePipelineConfig: (body: { config: PipelineConfigResponse['config']; expected_revision: number; secrets: Record<string, string | null> }) => request<PipelineConfigResponse>('/api/pipeline/config', { method: 'PUT', body: JSON.stringify(body) }),
  pipelineGraph: (eventId?: string) => request<PipelineGraph>(`/api/pipeline/graph${eventId ? `?event_id=${encodeURIComponent(eventId)}` : ''}`),
  testPipelineConnection: (task: 'research' | 'content_plan') => request<{ ok: boolean; models?: string[]; message: string }>('/api/pipeline/test-connection', { method: 'POST', body: JSON.stringify({ task }) }),
  plugins: () => request<PluginsResponse>('/api/plugins'),
  installPlugin: (id: string) => request<PluginsResponse>(`/api/plugins/${encodeURIComponent(id)}/install`, { method: 'POST' }),
  uninstallPlugin: (id: string) => request<PluginsResponse>(`/api/plugins/${encodeURIComponent(id)}/uninstall`, { method: 'POST' }),
  narration: (projectId: string, body: { expected_version: number; variant: string; scene_id: string; instruction: string }) => request(`/api/projects/${encodeURIComponent(projectId)}/narration`, { method: 'POST', body: JSON.stringify(body) }),
};
