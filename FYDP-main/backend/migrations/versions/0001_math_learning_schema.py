"""Create Mathematics learning schema and explicitly tagged starter Algebra sample."""

from uuid import UUID
import json

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_math_learning"
down_revision = None
branch_labels = None
depends_on = None


def json_literal(value):
    """Render a safely quoted PostgreSQL JSON literal for seed INSERT statements."""
    encoded = json.dumps(value, ensure_ascii=False).replace("'", "''")
    return f"'{encoded}'::json"


def upgrade():
    uid = postgresql.UUID(as_uuid=True)
    json_type = postgresql.JSON(astext_type=sa.Text())
    op.create_table("users",
        sa.Column("id", uid, primary_key=True), sa.Column("email", sa.String(320), nullable=False),
        sa.Column("username", sa.String(40), nullable=False), sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False), sa.Column("bio", sa.String(500), nullable=False),
        sa.Column("profile_visibility", sa.String(16), nullable=False), sa.Column("friend_requests_enabled", sa.Boolean(), nullable=False),
        sa.Column("show_online_status", sa.Boolean(), nullable=False), sa.Column("preferences", json_type, nullable=False),
        sa.Column("character", json_type, nullable=False), sa.Column("xp", sa.Integer(), nullable=False),
        sa.Column("gems", sa.Integer(), nullable=False), sa.Column("streak", sa.Integer(), nullable=False),
        sa.Column("longest_streak", sa.Integer(), nullable=False), sa.Column("last_active_date", sa.Date()), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("email", name="uq_users_email"), sa.UniqueConstraint("username", name="uq_users_username"))
    op.create_index("ix_users_email", "users", ["email"])
    op.create_index("ix_users_username", "users", ["username"])
    op.create_table("math_topics", sa.Column("id", uid, primary_key=True), sa.Column("slug", sa.String(80), nullable=False, unique=True), sa.Column("title", sa.String(120), nullable=False), sa.Column("description", sa.Text(), nullable=False), sa.Column("icon", sa.String(40), nullable=False), sa.Column("color", sa.String(16), nullable=False), sa.Column("order", sa.Integer(), nullable=False))
    op.create_index("ix_math_topics_slug", "math_topics", ["slug"])
    op.create_table("math_units", sa.Column("id", uid, primary_key=True), sa.Column("topic_id", uid, sa.ForeignKey("math_topics.id", ondelete="CASCADE"), nullable=False), sa.Column("slug", sa.String(80), nullable=False), sa.Column("title", sa.String(120), nullable=False), sa.Column("description", sa.Text(), nullable=False), sa.Column("order", sa.Integer(), nullable=False), sa.UniqueConstraint("topic_id", "slug", name="uq_unit_topic_slug"))
    op.create_index("ix_math_units_topic_id", "math_units", ["topic_id"])
    op.create_table("math_lessons", sa.Column("id", uid, primary_key=True), sa.Column("unit_id", uid, sa.ForeignKey("math_units.id", ondelete="CASCADE"), nullable=False), sa.Column("title", sa.String(160), nullable=False), sa.Column("difficulty", sa.String(16), nullable=False), sa.Column("order", sa.Integer(), nullable=False), sa.Column("content", json_type, nullable=False), sa.Column("xp_reward", sa.Integer(), nullable=False))
    op.create_index("ix_math_lessons_unit_id", "math_lessons", ["unit_id"])
    op.create_index("ix_math_lessons_difficulty", "math_lessons", ["difficulty"])
    op.create_table("math_questions", sa.Column("id", uid, primary_key=True), sa.Column("lesson_id", uid, sa.ForeignKey("math_lessons.id", ondelete="CASCADE"), nullable=False), sa.Column("prompt", sa.Text(), nullable=False), sa.Column("question_type", sa.String(24), nullable=False), sa.Column("options", json_type), sa.Column("answer_key", json_type, nullable=False), sa.Column("explanation", sa.Text(), nullable=False), sa.Column("points", sa.Integer(), nullable=False), sa.Column("order", sa.Integer(), nullable=False))
    op.create_index("ix_math_questions_lesson_id", "math_questions", ["lesson_id"])
    op.create_table("math_assessments", sa.Column("id", uid, primary_key=True), sa.Column("unit_id", uid, sa.ForeignKey("math_units.id", ondelete="CASCADE"), nullable=False), sa.Column("title", sa.String(160), nullable=False), sa.Column("pass_threshold", sa.Integer(), nullable=False), sa.Column("time_limit_minutes", sa.Integer()), sa.Column("question_ids", json_type, nullable=False))
    op.create_index("ix_math_assessments_unit_id", "math_assessments", ["unit_id"])
    op.create_table("refresh_sessions", sa.Column("jti", sa.String(36), primary_key=True), sa.Column("user_id", uid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False), sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False), sa.Column("revoked", sa.Boolean(), nullable=False))
    op.create_index("ix_refresh_sessions_user_id", "refresh_sessions", ["user_id"])
    op.create_table("tutor_messages", sa.Column("id", uid, primary_key=True), sa.Column("user_id", uid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False), sa.Column("role", sa.String(12), nullable=False), sa.Column("content", sa.Text(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_tutor_messages_user_id", "tutor_messages", ["user_id"])
    op.create_table("assessment_attempts", sa.Column("id", uid, primary_key=True), sa.Column("user_id", uid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False), sa.Column("assessment_id", uid, sa.ForeignKey("math_assessments.id", ondelete="CASCADE"), nullable=False), sa.Column("score", sa.Integer(), nullable=False), sa.Column("accuracy", sa.Float(), nullable=False), sa.Column("passed", sa.Boolean(), nullable=False), sa.Column("xp_earned", sa.Integer(), nullable=False), sa.Column("time_taken_seconds", sa.Integer(), nullable=False), sa.Column("idempotency_key", sa.String(80)), sa.Column("submitted_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False), sa.UniqueConstraint("user_id", "idempotency_key", name="uq_attempt_user_idempotency"))
    op.create_index("ix_assessment_attempts_user_id", "assessment_attempts", ["user_id"])
    op.create_index("ix_assessment_attempts_assessment_id", "assessment_attempts", ["assessment_id"])
    op.create_table("lesson_completions", sa.Column("id", uid, primary_key=True), sa.Column("user_id", uid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False), sa.Column("lesson_id", uid, sa.ForeignKey("math_lessons.id", ondelete="CASCADE"), nullable=False), sa.Column("completed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False), sa.UniqueConstraint("user_id", "lesson_id", name="uq_user_lesson_completion"))
    op.create_index("ix_lesson_completions_user_id", "lesson_completions", ["user_id"])
    op.create_index("ix_lesson_completions_lesson_id", "lesson_completions", ["lesson_id"])
    op.create_table("submitted_answers", sa.Column("id", uid, primary_key=True), sa.Column("attempt_id", uid, sa.ForeignKey("assessment_attempts.id", ondelete="CASCADE"), nullable=False), sa.Column("question_id", uid, sa.ForeignKey("math_questions.id", ondelete="CASCADE"), nullable=False), sa.Column("answer", json_type), sa.Column("is_correct", sa.Boolean(), nullable=False), sa.UniqueConstraint("attempt_id", "question_id", name="uq_attempt_question"))
    op.create_index("ix_submitted_answers_attempt_id", "submitted_answers", ["attempt_id"])
    op.create_table("topic_mastery", sa.Column("id", uid, primary_key=True), sa.Column("user_id", uid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False), sa.Column("topic_id", uid, sa.ForeignKey("math_topics.id", ondelete="CASCADE"), nullable=False), sa.Column("attempts", sa.Integer(), nullable=False), sa.Column("correct_answers", sa.Integer(), nullable=False), sa.Column("mastery", sa.Float(), nullable=False), sa.Column("recent_accuracy", json_type, nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False), sa.UniqueConstraint("user_id", "topic_id", name="uq_user_topic_mastery"))
    op.create_index("ix_topic_mastery_user_id", "topic_mastery", ["user_id"])
    op.create_index("ix_topic_mastery_topic_id", "topic_mastery", ["topic_id"])
    op.create_table("friend_requests", sa.Column("id", uid, primary_key=True), sa.Column("from_user_id", uid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False), sa.Column("to_user_id", uid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False), sa.Column("status", sa.String(16), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_friend_requests_from_user_id", "friend_requests", ["from_user_id"])
    op.create_index("ix_friend_requests_to_user_id", "friend_requests", ["to_user_id"])
    op.create_table("friend_links", sa.Column("id", uid, primary_key=True), sa.Column("user_id", uid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False), sa.Column("friend_id", uid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False), sa.UniqueConstraint("user_id", "friend_id", name="uq_friend_link"))
    op.create_index("ix_friend_links_user_id", "friend_links", ["user_id"])
    op.create_index("ix_friend_links_friend_id", "friend_links", ["friend_id"])
    op.create_table("shop_items", sa.Column("id", sa.String(80), primary_key=True), sa.Column("name", sa.String(120), nullable=False), sa.Column("description", sa.String(400), nullable=False), sa.Column("category", sa.String(32), nullable=False), sa.Column("price", sa.Integer(), nullable=False), sa.Column("icon", sa.String(48), nullable=False), sa.Column("rarity", sa.String(16), nullable=False), sa.Column("preview_color", sa.String(16), nullable=False))
    op.create_index("ix_shop_items_category", "shop_items", ["category"])
    op.create_table("inventory_items", sa.Column("id", uid, primary_key=True), sa.Column("user_id", uid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False), sa.Column("item_id", sa.String(80), sa.ForeignKey("shop_items.id", ondelete="CASCADE"), nullable=False), sa.Column("equipped", sa.Boolean(), nullable=False), sa.Column("purchased_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False), sa.UniqueConstraint("user_id", "item_id", name="uq_user_inventory_item"))
    op.create_index("ix_inventory_items_user_id", "inventory_items", ["user_id"])
    op.create_index("ix_inventory_items_item_id", "inventory_items", ["item_id"])

    topics = sa.table("math_topics", sa.column("id", postgresql.UUID(as_uuid=True)), sa.column("slug", sa.String), sa.column("title", sa.String), sa.column("description", sa.Text), sa.column("icon", sa.String), sa.column("color", sa.String), sa.column("order", sa.Integer))
    units = sa.table("math_units", sa.column("id", postgresql.UUID(as_uuid=True)), sa.column("topic_id", postgresql.UUID(as_uuid=True)), sa.column("slug", sa.String), sa.column("title", sa.String), sa.column("description", sa.Text), sa.column("order", sa.Integer))
    lessons = sa.table("math_lessons", sa.column("id", postgresql.UUID(as_uuid=True)), sa.column("unit_id", postgresql.UUID(as_uuid=True)), sa.column("title", sa.String), sa.column("difficulty", sa.String), sa.column("order", sa.Integer), sa.column("content", postgresql.JSON), sa.column("xp_reward", sa.Integer))
    questions = sa.table("math_questions", sa.column("id", postgresql.UUID(as_uuid=True)), sa.column("lesson_id", postgresql.UUID(as_uuid=True)), sa.column("prompt", sa.Text), sa.column("question_type", sa.String), sa.column("options", postgresql.JSON), sa.column("answer_key", postgresql.JSON), sa.column("explanation", sa.Text), sa.column("points", sa.Integer), sa.column("order", sa.Integer))
    assessment = sa.table("math_assessments", sa.column("id", postgresql.UUID(as_uuid=True)), sa.column("unit_id", postgresql.UUID(as_uuid=True)), sa.column("title", sa.String), sa.column("pass_threshold", sa.Integer), sa.column("time_limit_minutes", sa.Integer), sa.column("question_ids", postgresql.JSON))
    shop = sa.table("shop_items", sa.column("id", sa.String), sa.column("name", sa.String), sa.column("description", sa.String), sa.column("category", sa.String), sa.column("price", sa.Integer), sa.column("icon", sa.String), sa.column("rarity", sa.String), sa.column("preview_color", sa.String))

    topic_data = [
        ("00000000-0000-4000-8000-000000000001", "algebra", "Algebra", "Expressions, equations, and patterns.", "Calculator", "#16A34A", 1),
        ("00000000-0000-4000-8000-000000000002", "geometry", "Geometry", "Shapes, measurement, and spatial reasoning.", "Shapes", "#0EA5E9", 2),
        ("00000000-0000-4000-8000-000000000003", "trigonometry", "Trigonometry", "Angles and relationships in triangles.", "Triangle", "#8B5CF6", 3),
        ("00000000-0000-4000-8000-000000000004", "calculus", "Calculus", "Change, limits, and accumulation.", "TrendingUp", "#F97316", 4),
        ("00000000-0000-4000-8000-000000000005", "probability", "Probability", "Chance, data, and uncertainty.", "ChartNoAxesCombined", "#EC4899", 5),
    ]
    op.bulk_insert(topics, [dict(id=UUID(id), slug=slug, title=title, description=description, icon=icon, color=color, order=order) for id, slug, title, description, icon, color, order in topic_data])
    # Taxonomy entries beyond Algebra are intentionally empty until real course content is authored.
    unit_id = "10000000-0000-4000-8000-000000000001"
    lesson_id = "20000000-0000-4000-8000-000000000001"
    q1, q2 = "30000000-0000-4000-8000-000000000001", "30000000-0000-4000-8000-000000000002"
    op.bulk_insert(units, [dict(id=UUID(unit_id), topic_id=UUID("00000000-0000-4000-8000-000000000001"), slug="linear-equations", title="Linear equations", description="Solve one-step linear equations.", order=1)])
    lesson_content = [{"type": "text", "content": "An equation stays balanced when the same operation is applied to both sides."}, {"type": "code", "content": "x + 3 = 7\nSubtract 3 from both sides: x = 4"}, {"type": "tip", "content": "Check your result by substituting it into the original equation."}]
    # Explicit SQL keeps JSON seed values valid both in online migrations and Alembic --sql output.
    op.execute(sa.text(
        "INSERT INTO math_lessons (id, unit_id, title, difficulty, \"order\", content, xp_reward) "
        f"VALUES ('{lesson_id}', '{unit_id}', 'Solving a one-step equation', 'easy', 1, {json_literal(lesson_content)}, 30)"
    ))
    op.execute(sa.text(
        "INSERT INTO math_questions (id, lesson_id, prompt, question_type, options, answer_key, explanation, points, \"order\") "
        f"VALUES ('{q1}', '{lesson_id}', 'Solve: x + 3 = 7', 'multiple_choice', {json_literal(['x = 3', 'x = 4', 'x = 10'])}, {json_literal({'answer': 'x = 4'})}, 'Subtract 3 from both sides: x = 7 - 3 = 4.', 1, 1), "
        f"('{q2}', '{lesson_id}', 'Solve: 2x = 10', 'multiple_choice', {json_literal(['x = 5', 'x = 8', 'x = 12'])}, {json_literal({'answer': 'x = 5'})}, 'Divide both sides by 2: x = 10 / 2 = 5.', 1, 2)"
    ))
    op.execute(sa.text(
        "INSERT INTO math_assessments (id, unit_id, title, pass_threshold, time_limit_minutes, question_ids) "
        f"VALUES ('40000000-0000-4000-8000-000000000001', '{unit_id}', 'Linear equations check-in', 70, 10, {json_literal([q1, q2])})"
    ))
    op.bulk_insert(shop, [
        dict(id="outfit_scholar", name="Scholar Outfit", description="A focused look for your Mathematics journey.", category="outfits", price=100, icon="GraduationCap", rarity="common", preview_color="#1D4ED8"),
        dict(id="acc_glasses", name="Smart Glasses", description="A small accessory for curious minds.", category="accessories", price=75, icon="Glasses", rarity="common", preview_color="#0F172A"),
        dict(id="bg_galaxy", name="Galaxy Background", description="A starry backdrop for your profile.", category="backgrounds", price=150, icon="Galaxy", rarity="rare", preview_color="#1E1B4B"),
    ])


def downgrade():
    for table in ("inventory_items", "shop_items", "friend_links", "friend_requests", "topic_mastery", "submitted_answers", "lesson_completions", "assessment_attempts", "tutor_messages", "refresh_sessions", "math_assessments", "math_questions", "math_lessons", "math_units", "math_topics", "users"):
        op.drop_table(table)
