export type Score = number | null;

export type User = { id: string; username: string; role: string };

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
  factors?: Record<string, number | null>;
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
export type EventDetail = { event: EventItem; articles: Article[]; snapshots: Snapshot[]; report?: ResearchReport | null; project?: { id: string; current_version: number } | null; plan?: ContentPlan | null; artifacts?: Array<{ id: string; kind: string; size: number; created_at: string; plan_version_id: string; stale?: boolean }>; jobs?: Job[] };
export type Job = { id: string; kind: string; status: string; event_id?: string | null; attempts?: number; error?: string | null; created_at?: string; updated_at?: string; result?: Record<string, unknown> };
export type Source = { id: string; name: string; kind: string; url: string; region?: string; official?: boolean; enabled: boolean; interval_seconds: number; last_collected_at?: string | null; last_success_at?: string | null; error?: string | null };
export type Settings = { providers?: Record<string, { configured: boolean; model?: string; message?: string; web_url?: string }>; budget?: Record<string, number | null>; scoring?: Record<string, number>; [key: string]: unknown };
export type Publication = { id: string; event_id: string; platform: string; title: string; published_at: string; duration_seconds: number; production_minutes: number; metrics?: Array<{ recorded_at: string; window?: string; views?: number | null; completion_rate?: number | null; likes?: number | null; comments?: number | null; shares?: number | null }> };
export type Analytics = { [key: string]: unknown; publications?: number; metrics_count?: number; views?: number | null; completion_rate?: number | null; by_platform?: Array<{ platform: string; views: number | null; completion_rate: number | null }> };

export type ApiErrorShape = { detail?: string; message?: string };
