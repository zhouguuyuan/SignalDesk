export type Score = number | null;

export type User = { id: string; username: string; role: string };
export type AuthOptions = { login_mode: 'key' | 'account'; registration_enabled: boolean };

export type Tag = {
  id: string;
  slug: string;
  name: string;
  description?: string | null;
  aliases: string[];
  base_weight: number;
  blocked: boolean;
  is_system: boolean;
  weight: number;
  positive: number;
  negative: number;
};

export type TagPreference = { enabled: boolean; threshold: number; exploration_rate: number };
export type EventTag = Pick<Tag, 'id' | 'slug' | 'name' | 'weight' | 'blocked'> & { description?: string | null };
export type EventFeedback = { likes: number; dislikes: number };

export type EventItem = {
  id: string;
  title: string;
  summary?: string;
  event_type?: string;
  status: string;
  owner_id?: string | null;
  owner_name?: string | null;
  can_claim?: boolean;
  first_seen_at?: string;
  updated_at?: string;
  revision?: number;
  score: Score;
  score_coverage?: number;
  credibility?: string;
  entities?: string[];
  article_count?: number;
  selection?: { version: string; topic_admitted: boolean; eligible: boolean; importance: number | null; category: string; reason: string };
  factors?: Record<string, number | null>;
  tags?: EventTag[];
  interest_score?: number | null;
  interest_allowed?: boolean;
  interest_reason?: string;
  exploring?: boolean;
  my_feedback?: -1 | 0 | 1;
  feedback?: EventFeedback;
};

export type Article = {
  id: string;
  source_id?: string;
  url: string;
  title: string;
  content?: string;
  author?: string;
  language?: string;
  published_at?: string;
  discovered_at?: string;
};

export type Snapshot = {
  id: string;
  created_at: string;
  score: Score;
  coverage?: number;
  factors?: Record<string, number | null>;
  overseas_heat?: Score;
  domestic_heat?: Score;
};

export type EvidenceSource = { id: string; url: string; title: string; excerpt: string; retrieved_at?: string; kind?: string };
export type Fact = { id: string; text: string; source_ids: string[]; quotes?: Record<string, string>; status: 'confirmed' | 'claim' | 'conflict' | 'unknown' };
export type ResearchReport = {
  event_id: string;
  summary: string;
  event_type?: string;
  confirmed_facts?: Fact[];
  unconfirmed_claims?: Fact[];
  timeline?: Array<Record<string, unknown>>;
  technical_analysis?: Record<string, unknown>;
  benchmark_comparisons?: Array<Record<string, unknown>>;
  market_impact?: string[];
  audience_impact?: string[];
  content_angles?: string[];
  sources?: EvidenceSource[];
};
export type Scene = { id: string; duration_seconds: number; layout: string; headline: string; narration: string; bullets?: string[]; visual?: Record<string, unknown>; source_ids?: string[]; fact_ids?: string[] };
export type ContentVariant = { duration_seconds: number; scenes: Scene[] };
export type ContentPlan = { event_id: string; report_id: string; title: string; hook: string; variants: Record<'60s' | '90s' | '5min', ContentVariant> };
export type EventFeedbackSummary = { event_id?: string; my_feedback: -1 | 0 | 1; feedback: EventFeedback; tags?: EventTag[]; interest_score?: number | null; interest_allowed?: boolean; interest_reason?: string; exploring?: boolean };
export type EventTagSummary = { event_id?: string; tags: EventTag[]; interest_score?: number | null; interest_allowed?: boolean; interest_reason?: string; exploring?: boolean };

export type EventDetail = { event: EventItem; articles: Article[]; snapshots: Snapshot[]; report?: ResearchReport | null; project?: { id: string; current_version: number } | null; plan?: ContentPlan | null; artifacts?: Array<{ id: string; kind: string; size: number; created_at: string; plan_version_id: string; stale?: boolean }>; jobs?: Job[] };
export type Job = { id: string; kind: string; status: string; event_id?: string | null; attempts?: number; error?: string | null; created_at?: string; updated_at?: string; result?: Record<string, unknown> };
export type Source = { id: string; name: string; kind: string; url: string; region?: string; official?: boolean; enabled: boolean; interval_seconds: number; last_collected_at?: string | null; last_success_at?: string | null; error?: string | null };
export type Settings = { providers?: Record<string, { configured: boolean; model?: string; message?: string; web_url?: string }>; budget?: Record<string, number | null>; scoring?: Record<string, number>; scoring_config?: { preferences?: TagPreference; [key: string]: unknown }; role?: string; [key: string]: unknown };
export type Publication = { id: string; event_id: string; platform: string; title: string; published_at: string; duration_seconds: number; production_minutes: number; metrics?: Array<{ recorded_at: string; window?: string; views?: number | null; completion_rate?: number | null; likes?: number | null; comments?: number | null; shares?: number | null }> };
export type Analytics = { [key: string]: unknown; publications?: number; metrics_count?: number; views?: number | null; completion_rate?: number | null; by_platform?: Array<{ platform: string; views: number | null; completion_rate: number | null }> };

export type ModelRoute = {
  provider?: string;
  base_url?: string;
  model?: string;
  key_ref?: string;
  mode: 'metered' | 'gateway_plan';
  input_price?: number | null;
  output_price?: number | null;
  json_schema?: boolean;
  thinking?: boolean;
};
export type TopicConfig = { id: string; name: string; include: string[]; exclude: string[]; query: string; source_ids: string[] | null; tags: string[]; minimum_importance: number };
export type StageOptions = Record<'research' | 'plan' | 'narration' | 'ppt' | 'scripts' | 'subtitles' | 'preview' | 'bundle' | 'tts' | 'video' | 'notify', boolean>;
export type PipelineConfig = {
  schema_version: 1;
  revision: number;
  default_route: ModelRoute;
  routes: Record<string, ModelRoute>;
  daily_budget_usd: number | null;
  billing_consent: boolean;
  topic: TopicConfig;
  stages: StageOptions;
  plugins: { ppt: string; narration: string; tts: string; video: string };
  installed_plugins: string[];
  prompts: Record<string, string>;
};
export type PipelineConfigResponse = { config: PipelineConfig; secrets: Record<string, boolean>; presets: Array<{ id: string; name: string; verified_at: string | null; pricing_url?: string; route: ModelRoute }>; initialized: boolean };
export type PipelineGraphNode = { id: string; label: string; enabled: boolean; status: string; reason?: string | null; plugin_id?: string; optional?: boolean };
export type PipelineGraph = { nodes: PipelineGraphNode[]; edges: Array<{ source: string; target: string }>; revision: number; topic: TopicConfig };
export type PluginItem = { id: string; name: string; description: string; version: string; capabilities: string[]; installed: boolean; bundled: boolean; license: string; requirements: string[] };
export type PluginAdapter = { id: string; name: string; version: string; capabilities: string[] };
export type PluginsResponse = { items: PluginItem[]; adapters?: PluginAdapter[] };
export type ApiErrorShape = { detail?: string; message?: string };
