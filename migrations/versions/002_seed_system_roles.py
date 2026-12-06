"""Seed core roles and assign existing roleless users.

Revision ID: 002_seed_system_roles
Revises: 001_initial_auth
"""

import sqlalchemy as sa
from alembic import op

revision = "002_seed_system_roles"
down_revision = "001_initial_auth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    roles = (
        ("00000000-0000-0000-0000-000000000001", "normal_user"),
        ("00000000-0000-0000-0000-000000000002", "sub_admin"),
        ("00000000-0000-0000-0000-000000000003", "super_admin"),
    )
    for role_id, role_name in roles:
        op.execute(
            sa.text(
                """
                INSERT INTO roles (id, name, created_at, updated_at)
                VALUES (CAST(:id AS UUID), :name, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                ON CONFLICT (name) DO NOTHING
                """
            ).bindparams(id=role_id, name=role_name)
        )

    op.execute(
        """
        INSERT INTO user_roles (user_id, role_id)
        SELECT users.id, roles.id
        FROM users
        CROSS JOIN roles
        WHERE roles.name = 'normal_user'
          AND NOT EXISTS (
              SELECT 1
              FROM user_roles
              WHERE user_roles.user_id = users.id
          )
        ON CONFLICT DO NOTHING
        """
    )


def downgrade() -> None:
    # Keep seeded roles because user assignments may depend on them.
    pass
