"""Add shared content tags and explicit member feedback."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004_tag_preferences"
down_revision = "0003_ai_selection"
branch_labels = None
depends_on = None

# Frozen historical copy; revision 0006 translates untouched defaults without changing aliases.
_SEEDS = (
    ("10000000-0000-4000-8000-000000000001", "model-release", "模型发布", "新模型、模型版本或权重发布", ["模型发布", "model release", "foundation model", "language model"]),
    ("10000000-0000-4000-8000-000000000002", "reasoning-models", "推理模型", "推理模型与推理能力", ["推理模型", "reasoning model", "reasoning models"]),
    ("10000000-0000-4000-8000-000000000003", "ai-agents", "AI Agent", "智能体、代理和自主工具调用", ["智能体", "AI agent", "AI agents", "autonomous agent"]),
    ("10000000-0000-4000-8000-000000000004", "ai-coding", "AI 编程", "编程助手、代码生成与软件工程 AI", ["AI 编程", "code generation", "coding assistant", "AI coding"]),
    ("10000000-0000-4000-8000-000000000005", "multimodal", "多模态", "文本、图像、音频、视频等多模态能力", ["多模态", "multimodal"]),
    ("10000000-0000-4000-8000-000000000006", "image-generation", "图像生成", "图像生成、编辑和视觉创作模型", ["图像生成", "图片生成", "image generation", "text-to-image"]),
    ("10000000-0000-4000-8000-000000000007", "video-generation", "视频生成", "视频生成与视频编辑模型", ["视频生成", "video generation", "text-to-video"]),
    ("10000000-0000-4000-8000-000000000008", "voice-audio", "语音与音频", "语音识别、合成和音频模型", ["语音识别", "语音合成", "音频模型", "speech synthesis", "audio model"]),
    ("10000000-0000-4000-8000-000000000009", "robotics", "机器人", "机器人硬件、控制与具身智能", ["机器人", "具身智能", "robotics", "embodied intelligence"]),
    ("10000000-0000-4000-8000-00000000000a", "autonomous-driving", "自动驾驶", "自动驾驶与辅助驾驶技术", ["自动驾驶", "辅助驾驶", "autonomous driving", "self-driving"]),
    ("10000000-0000-4000-8000-00000000000b", "open-source-models", "开源模型", "开源模型与开放权重生态", ["开源模型", "开放权重", "open source model", "open weights"]),
    ("10000000-0000-4000-8000-00000000000c", "training-finetuning", "训练与微调", "预训练、训练方法与微调技术", ["模型训练", "微调", "fine-tuning", "model training", "pretraining"]),
    ("10000000-0000-4000-8000-00000000000d", "inference-deployment", "推理部署", "推理服务、部署和模型运行时", ["推理部署", "模型部署", "inference deployment", "model serving", "inference server"]),
    ("10000000-0000-4000-8000-00000000000e", "chips-compute", "芯片算力", "AI 芯片、算力和数据中心基础设施", ["AI 芯片", "算力", "AI chip", "AI accelerator", "compute cluster"]),
    ("10000000-0000-4000-8000-00000000000f", "ai-products", "AI 应用产品", "面向用户的 AI 应用和产品", ["AI 应用", "AI 产品", "AI application", "AI product"]),
    ("10000000-0000-4000-8000-000000000010", "benchmarks", "评测与基准", "模型评测、基准和排行榜", ["模型评测", "基准测试", "benchmark", "model evaluation", "leaderboard"]),
    ("10000000-0000-4000-8000-000000000011", "frontier-research", "前沿研究", "人工智能前沿论文和研究进展", ["前沿研究", "AI 研究", "AI research", "machine learning research"]),
    ("10000000-0000-4000-8000-000000000012", "business-funding", "商业与融资", "AI 公司商业动态、投资和融资", ["AI 融资", "人工智能公司", "AI funding", "AI startup", "acquisition"]),
    ("10000000-0000-4000-8000-000000000013", "safety-alignment", "安全与对齐", "模型安全、治理和对齐研究", ["AI 安全", "模型对齐", "AI safety", "alignment", "model safety"]),
    ("10000000-0000-4000-8000-000000000014", "policy-copyright", "政策与版权", "人工智能监管、政策和版权问题", ["AI 政策", "人工智能监管", "AI regulation", "AI copyright", "copyright"]),
    ("10000000-0000-4000-8000-000000000015", "unknown", "待分类", "尚未命中主题标签的内容", []),
)


def upgrade():
    op.create_table(
        "tags",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("slug", sa.String(80), nullable=False, unique=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("aliases", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("base_weight", sa.Float(), nullable=False, server_default="1"),
        sa.Column("blocked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_system", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("base_weight >= 0 AND base_weight <= 10", name="ck_tags_base_weight"),
    )
    op.create_table(
        "event_tags",
        sa.Column("event_id", sa.String(36), sa.ForeignKey("events.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("tag_id", sa.String(36), sa.ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("share", sa.Float(), nullable=False, server_default="1"),
        sa.CheckConstraint("share >= 0 AND share <= 1", name="ck_event_tags_share"),
    )
    op.create_index("ix_event_tags_tag_id", "event_tags", ["tag_id"])
    op.create_table(
        "event_feedback",
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("event_id", sa.String(36), sa.ForeignKey("events.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("value", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "event_id", name="uq_event_feedback_user_event"),
        sa.CheckConstraint("value IN (-1, 0, 1)", name="ck_event_feedback_value"),
    )
    op.create_index("ix_event_feedback_event_id", "event_feedback", ["event_id"])
    for tag_id, slug, name, description, aliases in _SEEDS:
        op.execute(
            sa.text(
                "INSERT INTO tags (id, slug, name, description, aliases, base_weight, blocked, is_system) "
                "VALUES (:id, :slug, :name, :description, CAST(:aliases AS jsonb), 1, false, :is_system) "
                "ON CONFLICT (slug) DO NOTHING"
            ).bindparams(
                id=tag_id, slug=slug, name=name, description=description,
                aliases=__import__("json").dumps(aliases, ensure_ascii=False), is_system=(slug == "unknown"),
            )
        )


def downgrade():
    op.drop_index("ix_event_feedback_event_id", table_name="event_feedback")
    op.drop_table("event_feedback")
    op.drop_index("ix_event_tags_tag_id", table_name="event_tags")
    op.drop_table("event_tags")
    op.drop_table("tags")
