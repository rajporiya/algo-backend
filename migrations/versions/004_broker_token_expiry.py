"""track when a broker login expires (Zerodha daily login)

Revision ID: 004_broker_token_expiry
Revises: 003_broker_copy_trading
"""

import sqlalchemy as sa
from alembic import op

revision = "004_broker_token_expiry"
down_revision = "003_broker_copy_trading"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "broker_accounts",
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("broker_accounts", "token_expires_at")
