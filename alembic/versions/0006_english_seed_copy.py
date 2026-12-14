"""Translate untouched built-in tag copy while preserving administrator edits."""
from alembic import op
import sqlalchemy as sa

revision = "0006_english_seed_copy"
down_revision = "0005_pipeline_routes"
branch_labels = None
depends_on = None

# Historical literals identify migration-owned defaults, not user-facing copy.
# Keep migrations self-contained rather than importing mutable application seeds.
_COPY = (
    ('10000000-0000-4000-8000-000000000001', 'model-release', '模型发布', 'Model releases', '新模型、模型版本或权重发布', 'New models, model versions, or weight releases'),
    ('10000000-0000-4000-8000-000000000002', 'reasoning-models', '推理模型', 'Reasoning models', '推理模型与推理能力', 'Reasoning models and capabilities'),
    ('10000000-0000-4000-8000-000000000003', 'ai-agents', 'AI Agent', 'AI Agent', '智能体、代理和自主工具调用', 'Agents and autonomous tool use'),
    ('10000000-0000-4000-8000-000000000004', 'ai-coding', 'AI 编程', 'AI coding', '编程助手、代码生成与软件工程 AI', 'Coding assistants, code generation, and AI for software engineering'),
    ('10000000-0000-4000-8000-000000000005', 'multimodal', '多模态', 'Multimodal', '文本、图像、音频、视频等多模态能力', 'Multimodal capabilities across text, images, audio, and video'),
    ('10000000-0000-4000-8000-000000000006', 'image-generation', '图像生成', 'Image generation', '图像生成、编辑和视觉创作模型', 'Models for image generation, editing, and visual creation'),
    ('10000000-0000-4000-8000-000000000007', 'video-generation', '视频生成', 'Video generation', '视频生成与视频编辑模型', 'Video generation and editing models'),
    ('10000000-0000-4000-8000-000000000008', 'voice-audio', '语音与音频', 'Speech and audio', '语音识别、合成和音频模型', 'Speech recognition, synthesis, and audio models'),
    ('10000000-0000-4000-8000-000000000009', 'robotics', '机器人', 'Robotics', '机器人硬件、控制与具身智能', 'Robot hardware, control, and embodied intelligence'),
    ('10000000-0000-4000-8000-00000000000a', 'autonomous-driving', '自动驾驶', 'Autonomous driving', '自动驾驶与辅助驾驶技术', 'Autonomous and assisted driving technologies'),
    ('10000000-0000-4000-8000-00000000000b', 'open-source-models', '开源模型', 'Open-source models', '开源模型与开放权重生态', 'Open-source models and the open-weights ecosystem'),
    ('10000000-0000-4000-8000-00000000000c', 'training-finetuning', '训练与微调', 'Training and fine-tuning', '预训练、训练方法与微调技术', 'Pretraining, training methods, and fine-tuning'),
    ('10000000-0000-4000-8000-00000000000d', 'inference-deployment', '推理部署', 'Inference and deployment', '推理服务、部署和模型运行时', 'Inference services, deployment, and model runtimes'),
    ('10000000-0000-4000-8000-00000000000e', 'chips-compute', '芯片算力', 'Chips and compute', 'AI 芯片、算力和数据中心基础设施', 'AI chips, compute, and data center infrastructure'),
    ('10000000-0000-4000-8000-00000000000f', 'ai-products', 'AI 应用产品', 'AI applications', '面向用户的 AI 应用和产品', 'User-facing AI applications and products'),
    ('10000000-0000-4000-8000-000000000010', 'benchmarks', '评测与基准', 'Evaluation and benchmarks', '模型评测、基准和排行榜', 'Model evaluation, benchmarks, and leaderboards'),
    ('10000000-0000-4000-8000-000000000011', 'frontier-research', '前沿研究', 'Frontier research', '人工智能前沿论文和研究进展', 'Frontier AI papers and research developments'),
    ('10000000-0000-4000-8000-000000000012', 'business-funding', '商业与融资', 'Business and funding', 'AI 公司商业动态、投资和融资', 'AI company developments, investment, and funding'),
    ('10000000-0000-4000-8000-000000000013', 'safety-alignment', '安全与对齐', 'Safety and alignment', '模型安全、治理和对齐研究', 'Model safety, governance, and alignment research'),
    ('10000000-0000-4000-8000-000000000014', 'policy-copyright', '政策与版权', 'Policy and copyright', '人工智能监管、政策和版权问题', 'AI regulation, policy, and copyright'),
    ('10000000-0000-4000-8000-000000000015', 'unknown', '待分类', 'Unclassified', '尚未命中主题标签的内容', 'Content that has not matched a topic tag yet'),
)


def _replace(*, reverse=False):
    tags = sa.table("tags", sa.column("id", sa.String()), sa.column("slug", sa.String()),
                    sa.column("name", sa.String()), sa.column("description", sa.Text()))
    for tag_id, slug, old_name, new_name, old_description, new_description in _COPY:
        for field, before, after in (("name", old_name, new_name),
                                     ("description", old_description, new_description)):
            if before == after:
                continue
            if reverse:
                before, after = after, before
            op.execute(tags.update().where(tags.c.id == op.inline_literal(tag_id))
                       .where(tags.c.slug == op.inline_literal(slug))
                       .where(tags.c[field] == op.inline_literal(before))
                       .values({field: op.inline_literal(after)}))


def upgrade():
    _replace()


def downgrade():
    _replace(reverse=True)
