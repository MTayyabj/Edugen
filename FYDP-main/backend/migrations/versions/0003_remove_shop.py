"""Remove shop inventory tables and gem balances."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0003_remove_shop"
down_revision = "0002_google_auth"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_table("inventory_items")
    op.drop_table("shop_items")
    op.drop_column("users", "gems")


def downgrade():
    # The removed inventory and balances cannot be recovered; this restores schema only.
    op.add_column("users", sa.Column("gems", sa.Integer(), nullable=False, server_default=sa.text("0")))
    op.create_table(
        "shop_items",
        sa.Column("id", sa.String(80), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(400), nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("price", sa.Integer(), nullable=False),
        sa.Column("icon", sa.String(48), nullable=False),
        sa.Column("rarity", sa.String(16), nullable=False),
        sa.Column("preview_color", sa.String(16), nullable=False),
    )
    op.create_index("ix_shop_items_category", "shop_items", ["category"])
    uid = postgresql.UUID(as_uuid=True)
    op.create_table(
        "inventory_items",
        sa.Column("id", uid, primary_key=True),
        sa.Column("user_id", uid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("item_id", sa.String(80), sa.ForeignKey("shop_items.id", ondelete="CASCADE"), nullable=False),
        sa.Column("equipped", sa.Boolean(), nullable=False),
        sa.Column("purchased_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "item_id", name="uq_user_inventory_item"),
    )
    op.create_index("ix_inventory_items_user_id", "inventory_items", ["user_id"])
    op.create_index("ix_inventory_items_item_id", "inventory_items", ["item_id"])
