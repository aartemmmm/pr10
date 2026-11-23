"""Correlation ID заказа и сохранённый carrier для отложенной публикации."""

from alembic import op
import sqlalchemy as sa

revision = "ob901"
down_revision = "cb001"
branch_labels = None
depends_on = None


def upgrade():
    """Существующие события получают пустые headers; ID старого заказа задаётся лениво."""
    op.add_column("orders", sa.Column("correlation_id", sa.String(128), nullable=True))
    op.add_column(
        "outbox", sa.Column("headers", sa.JSON(), nullable=False, server_default="{}")
    )


def downgrade():
    """Удалить только добавленные поля, сохранив бизнес-таблицы."""
    op.drop_column("outbox", "headers")
    op.drop_column("orders", "correlation_id")
