"""Add Google identity support and allow accounts without local passwords."""

from alembic import op
import sqlalchemy as sa


revision = "0002_google_auth"
down_revision = "0001_math_learning"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("users", "password_hash", existing_type=sa.String(length=255), nullable=True)
    op.add_column("users", sa.Column("google_sub", sa.String(length=255), nullable=True))
    op.create_index("ix_users_google_sub", "users", ["google_sub"], unique=True)


def downgrade():
    # Preserve rows while restoring the legacy NOT NULL password column. An empty
    # value cannot authenticate because the password login handler rejects it.
    op.execute("UPDATE users SET password_hash = '' WHERE password_hash IS NULL")
    op.drop_index("ix_users_google_sub", table_name="users")
    op.drop_column("users", "google_sub")
    op.alter_column("users", "password_hash", existing_type=sa.String(length=255), nullable=False)
