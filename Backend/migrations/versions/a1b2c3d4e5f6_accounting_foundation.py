"""Accounting foundation: immutable opening balances, linked reversals, periods and idempotent commands."""
from alembic import op
import sqlalchemy as sa

revision = "a1b2c3d4e5f6"
down_revision = "9c407d8ea516"
branch_labels = depends_on = None


def upgrade():
    for table in ("customers", "suppliers"):
        with op.batch_alter_table(table) as batch:
            batch.add_column(
                sa.Column(
                    "current_balance",
                    sa.Numeric(10, 2),
                    nullable=False,
                    server_default=sa.text("0.00"),
                )
            )
            batch.add_column(
                sa.Column(
                    "opening_journal_id",
                    sa.Integer(),
                    sa.ForeignKey(
                        "journal_entries.id",
                        name=f"fk_{table}_opening_journal_id",
                        ondelete="RESTRICT",
                    ),
                    nullable=True,
                )
            )
            batch.add_column(
                sa.Column(
                    "legacy_balance_migrated",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.text("false"),
                )
            )
            batch.create_unique_constraint(
                f"uq_{table}_opening_journal_id", ["opening_journal_id"]
            )

        # Preserve pre-existing running balances in current_balance without inventing
        # or overwriting historical opening_balance records.
        op.execute(
            sa.text(
                f"UPDATE {table} SET current_balance = opening_balance, legacy_balance_migrated = true"
            )
        )

    with op.batch_alter_table("financial_accounts") as batch:
        batch.add_column(
            sa.Column(
                "opening_journal_id",
                sa.Integer(),
                sa.ForeignKey(
                    "journal_entries.id",
                    name="fk_financial_accounts_opening_journal_id",
                    ondelete="RESTRICT",
                ),
                nullable=True,
            )
        )
        batch.add_column(
            sa.Column(
                "allow_overdraft",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("false"),
            )
        )
        batch.create_unique_constraint(
            "uq_financial_accounts_opening_journal_id", ["opening_journal_id"]
        )

    with op.batch_alter_table("journal_entries") as batch:
        batch.add_column(
            sa.Column(
                "reversed_entry_id",
                sa.Integer(),
                sa.ForeignKey(
                    "journal_entries.id",
                    name="fk_journal_entries_reversed_entry_id",
                    ondelete="RESTRICT",
                ),
                nullable=True,
            )
        )
        batch.add_column(sa.Column("request_key", sa.String(length=80), nullable=True))
        batch.add_column(sa.Column("operation_type", sa.String(length=40), nullable=True))
        batch.create_unique_constraint(
            "uq_journal_entries_reversed_entry_id", ["reversed_entry_id"]
        )
        batch.create_unique_constraint(
            "uq_journal_entries_request_key", ["request_key"]
        )

    op.create_table(
        "accounting_periods",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column(
            "is_closed",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "closed_by_id",
            sa.Integer(),
            sa.ForeignKey("users.id", name="fk_accounting_periods_closed_by_id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "audit_history",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("start_date <= end_date", name="ck_accounting_periods_date_range"),
    )
    op.create_index(
        "ix_accounting_periods_dates", "accounting_periods", ["start_date", "end_date"]
    )

    op.create_table(
        "accounting_commands",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("request_key", sa.String(length=80), nullable=False, unique=True),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", name="fk_accounting_commands_user_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )


def downgrade():
    connection = op.get_bind()
    if connection.execute(sa.text("SELECT COUNT(*) FROM accounting_commands")).scalar():
        raise RuntimeError(
            "Cannot discard accounting command audit history. Restore a verified backup instead."
        )
    if connection.execute(sa.text("SELECT COUNT(*) FROM accounting_periods")).scalar():
        raise RuntimeError(
            "Cannot discard accounting period records. Restore a verified backup instead."
        )

    op.drop_table("accounting_commands")
    op.drop_index("ix_accounting_periods_dates", table_name="accounting_periods")
    op.drop_table("accounting_periods")

    with op.batch_alter_table("journal_entries") as batch:
        batch.drop_constraint("uq_journal_entries_request_key", type_="unique")
        batch.drop_constraint("uq_journal_entries_reversed_entry_id", type_="unique")
        batch.drop_constraint("fk_journal_entries_reversed_entry_id", type_="foreignkey")
        batch.drop_column("operation_type")
        batch.drop_column("request_key")
        batch.drop_column("reversed_entry_id")

    with op.batch_alter_table("financial_accounts") as batch:
        batch.drop_constraint("uq_financial_accounts_opening_journal_id", type_="unique")
        batch.drop_constraint("fk_financial_accounts_opening_journal_id", type_="foreignkey")
        batch.drop_column("allow_overdraft")
        batch.drop_column("opening_journal_id")

    for table in ("suppliers", "customers"):
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(f"uq_{table}_opening_journal_id", type_="unique")
            batch.drop_constraint(f"fk_{table}_opening_journal_id", type_="foreignkey")
            batch.drop_column("legacy_balance_migrated")
            batch.drop_column("opening_journal_id")
            batch.drop_column("current_balance")
