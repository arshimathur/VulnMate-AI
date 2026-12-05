"""Mark user-supplied CWE references as unverified.

Revision ID: 0010_cwe_verification_provenance
Revises: 0009_assessments_findings
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0010_cwe_verification_provenance"
down_revision: Union[str, None] = "0009_assessments_findings"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("findings", sa.Column("cwe_verified", sa.Boolean(), nullable=False, server_default=sa.text("0")))


def downgrade() -> None:
    with op.batch_alter_table("findings") as batch_op:
        batch_op.drop_column("cwe_verified")
