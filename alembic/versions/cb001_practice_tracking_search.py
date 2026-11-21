"""Описание блюда и версии состояния заказов."""
from alembic import op
import sqlalchemy as sa

revision = "cb001"
down_revision = "5d7e91a0c234"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("menu_items", sa.Column("description", sa.String(), nullable=False, server_default=""))
    op.add_column("menu_items", sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()))
    op.add_column("orders", sa.Column("version", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("orders", sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()))


def downgrade():
    op.drop_column("orders", "updated_at")
    op.drop_column("orders", "version")
    op.drop_column("menu_items", "updated_at")
    op.drop_column("menu_items", "description")
