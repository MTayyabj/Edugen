"""Associate generated lessons with catalog topics and units."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0005_gen_lesson_catalog"
down_revision = "0004_kg_rag_content"
branch_labels = None
depends_on = None


def upgrade():
    uuid_type = postgresql.UUID(as_uuid=True)
    op.add_column("generated_lessons", sa.Column("topic_id", uuid_type, nullable=True))
    op.add_column("generated_lessons", sa.Column("unit_id", uuid_type, nullable=True))
    op.create_foreign_key(
        "fk_generated_lessons_topic_id_math_topics",
        "generated_lessons", "math_topics", ["topic_id"], ["id"], ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_generated_lessons_unit_id_math_units",
        "generated_lessons", "math_units", ["unit_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index("ix_generated_lessons_topic_id", "generated_lessons", ["topic_id"])
    op.create_index("ix_generated_lessons_unit_id", "generated_lessons", ["unit_id"])


def downgrade():
    op.drop_index("ix_generated_lessons_unit_id", table_name="generated_lessons")
    op.drop_index("ix_generated_lessons_topic_id", table_name="generated_lessons")
    op.drop_constraint("fk_generated_lessons_unit_id_math_units", "generated_lessons", type_="foreignkey")
    op.drop_constraint("fk_generated_lessons_topic_id_math_topics", "generated_lessons", type_="foreignkey")
    op.drop_column("generated_lessons", "unit_id")
    op.drop_column("generated_lessons", "topic_id")
