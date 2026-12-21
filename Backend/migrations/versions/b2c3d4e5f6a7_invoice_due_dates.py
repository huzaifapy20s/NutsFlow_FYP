"""Add nullable due_date to sales and purchases without inventing historical due dates."""
from alembic import op
import sqlalchemy as sa

revision = "b2c3d4e5f6a7"
down_revision = "a1b2c3d4e5f6"
branch_labels = depends_on = None


def upgrade():
    for table in ("sales", "purchases"):
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("due_date", sa.Date(), nullable=True))
            batch.create_index(f"ix_{table}_due_date", ["due_date"], unique=False)


def downgrade():
    for table in ("purchases", "sales"):
        with op.batch_alter_table(table) as batch:
            batch.drop_index(f"ix_{table}_due_date")
            batch.drop_column("due_date")
