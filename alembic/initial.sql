CREATE TABLE model_calls (
	id VARCHAR(36) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	provider TEXT NOT NULL,
	model TEXT NOT NULL,
	task VARCHAR(80) NOT NULL,
	input_tokens INTEGER,
	output_tokens INTEGER,
	estimated_cost FLOAT,
	reserved_cost FLOAT NOT NULL,
	elapsed_seconds FLOAT,
	status VARCHAR(30) NOT NULL,
	error TEXT,
	PRIMARY KEY (id)
);

CREATE TABLE sources (
	id VARCHAR(80) NOT NULL,
	name VARCHAR(200) NOT NULL,
	kind VARCHAR(40) NOT NULL,
	url TEXT NOT NULL,
	region VARCHAR(20) NOT NULL,
	official BOOLEAN NOT NULL,
	enabled BOOLEAN NOT NULL,
	interval_seconds INTEGER NOT NULL,
	options JSONB NOT NULL,
	cursor JSONB NOT NULL,
	last_collected_at TIMESTAMP WITH TIME ZONE,
	last_success_at TIMESTAMP WITH TIME ZONE,
	error TEXT,
	PRIMARY KEY (id)
);

CREATE TABLE users (
	id VARCHAR(36) NOT NULL,
	username VARCHAR(100) NOT NULL,
	password_hash TEXT NOT NULL,
	role VARCHAR(20) NOT NULL,
	feishu_open_id VARCHAR(200),
	feishu_tenant_key VARCHAR(200),
	active BOOLEAN NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (username),
	UNIQUE (feishu_open_id)
);

CREATE TABLE articles (
	id VARCHAR(36) NOT NULL,
	source_id VARCHAR(80) NOT NULL,
	url TEXT NOT NULL,
	title TEXT NOT NULL,
	content TEXT NOT NULL,
	content_hash VARCHAR(64) NOT NULL,
	author TEXT,
	language VARCHAR(20) NOT NULL,
	published_at TIMESTAMP WITH TIME ZONE,
	discovered_at TIMESTAMP WITH TIME ZONE NOT NULL,
	metrics JSONB NOT NULL,
	entities JSONB NOT NULL,
	embedding VECTOR,
	embedding_model TEXT,
	PRIMARY KEY (id),
	CONSTRAINT uq_article_source_url UNIQUE (source_id, url),
	FOREIGN KEY(source_id) REFERENCES sources (id)
);

CREATE TABLE events (
	id VARCHAR(36) NOT NULL,
	title TEXT NOT NULL,
	summary TEXT NOT NULL,
	event_type VARCHAR(40) NOT NULL,
	status VARCHAR(30) NOT NULL,
	first_seen_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	revision INTEGER NOT NULL,
	score FLOAT,
	score_coverage FLOAT NOT NULL,
	factors JSONB NOT NULL,
	credibility VARCHAR(30) NOT NULL,
	entities JSONB NOT NULL,
	owner_id VARCHAR(36),
	PRIMARY KEY (id),
	FOREIGN KEY(owner_id) REFERENCES users (id)
);

CREATE TABLE sessions (
	id VARCHAR(64) NOT NULL,
	user_id VARCHAR(36) NOT NULL,
	csrf_token VARCHAR(64) NOT NULL,
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE TABLE event_articles (
	event_id VARCHAR(36) NOT NULL,
	article_id VARCHAR(36) NOT NULL,
	method VARCHAR(40) NOT NULL,
	PRIMARY KEY (event_id, article_id),
	FOREIGN KEY(event_id) REFERENCES events (id),
	FOREIGN KEY(article_id) REFERENCES articles (id)
);

CREATE TABLE event_snapshots (
	id VARCHAR(36) NOT NULL,
	event_id VARCHAR(36) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	score FLOAT,
	coverage FLOAT NOT NULL,
	factors JSONB NOT NULL,
	overseas_heat FLOAT,
	domestic_heat FLOAT,
	config_version VARCHAR(100) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(event_id) REFERENCES events (id)
);

CREATE TABLE jobs (
	id VARCHAR(36) NOT NULL,
	kind VARCHAR(40) NOT NULL,
	event_id VARCHAR(36),
	payload JSONB NOT NULL,
	idempotency_key TEXT NOT NULL,
	status VARCHAR(30) NOT NULL,
	attempts INTEGER NOT NULL,
	attempt_token INTEGER NOT NULL,
	worker_id TEXT,
	lease_until TIMESTAMP WITH TIME ZONE,
	run_after TIMESTAMP WITH TIME ZONE NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	error TEXT,
	result JSONB NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(event_id) REFERENCES events (id),
	UNIQUE (idempotency_key)
);

CREATE TABLE research_reports (
	id VARCHAR(36) NOT NULL,
	event_id VARCHAR(36) NOT NULL,
	version INTEGER NOT NULL,
	event_revision INTEGER NOT NULL,
	selection_snapshot JSONB NOT NULL,
	data JSONB NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (event_id, version),
	FOREIGN KEY(event_id) REFERENCES events (id)
);

CREATE TABLE content_projects (
	id VARCHAR(36) NOT NULL,
	event_id VARCHAR(36) NOT NULL,
	report_id VARCHAR(36),
	current_version INTEGER NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (event_id),
	FOREIGN KEY(event_id) REFERENCES events (id),
	FOREIGN KEY(report_id) REFERENCES research_reports (id)
);

CREATE TABLE content_plan_versions (
	id VARCHAR(36) NOT NULL,
	project_id VARCHAR(36) NOT NULL,
	version INTEGER NOT NULL,
	data JSONB NOT NULL,
	created_by VARCHAR(36),
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (project_id, version),
	FOREIGN KEY(project_id) REFERENCES content_projects (id),
	FOREIGN KEY(created_by) REFERENCES users (id)
);

CREATE TABLE artifacts (
	id VARCHAR(36) NOT NULL,
	event_id VARCHAR(36) NOT NULL,
	plan_version_id VARCHAR(36) NOT NULL,
	kind VARCHAR(100) NOT NULL,
	path TEXT NOT NULL,
	media_type VARCHAR(100) NOT NULL,
	size INTEGER NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (plan_version_id, kind),
	FOREIGN KEY(event_id) REFERENCES events (id),
	FOREIGN KEY(plan_version_id) REFERENCES content_plan_versions (id)
);

CREATE TABLE publications (
	id VARCHAR(36) NOT NULL,
	event_id VARCHAR(36) NOT NULL,
	plan_version_id VARCHAR(36) NOT NULL,
	platform VARCHAR(80) NOT NULL,
	external_id TEXT,
	title TEXT NOT NULL,
	published_at TIMESTAMP WITH TIME ZONE NOT NULL,
	duration_seconds FLOAT NOT NULL,
	production_minutes FLOAT NOT NULL,
	score_snapshot JSONB NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(event_id) REFERENCES events (id),
	FOREIGN KEY(plan_version_id) REFERENCES content_plan_versions (id)
);

CREATE TABLE performance_metrics (
	id VARCHAR(36) NOT NULL,
	publication_id VARCHAR(36) NOT NULL,
	recorded_at TIMESTAMP WITH TIME ZONE NOT NULL,
	"window" VARCHAR(20) NOT NULL,
	views INTEGER,
	completion_rate FLOAT,
	likes INTEGER,
	comments INTEGER,
	shares INTEGER,
	followers INTEGER,
	source VARCHAR(40) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(publication_id) REFERENCES publications (id)
);

CREATE INDEX ix_article_hash ON articles (content_hash);

CREATE INDEX ix_events_status ON events (status);

CREATE INDEX ix_event_snapshots_event_id ON event_snapshots (event_id);

CREATE INDEX ix_jobs_ready ON jobs (status, run_after);
