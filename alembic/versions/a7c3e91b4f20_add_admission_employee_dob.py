"""add admission_no, employee_id, date_of_birth and nullable email to users

Revision ID: a7c3e91b4f20
Revises: ef5aa1289239
Create Date: 2026-12-24 13:12:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a7c3e91b4f20"
down_revision: Union[str, None] = "ef5aa1289239"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.add_column(sa.Column("admission_no", sa.String(length=60), nullable=True))
        batch_op.add_column(sa.Column("employee_id", sa.String(length=60), nullable=True))
        batch_op.add_column(sa.Column("date_of_birth", sa.Date(), nullable=True))
        batch_op.alter_column("email", existing_type=sa.String(length=255), nullable=True)
        batch_op.create_unique_constraint("uq_users_admission_no", ["admission_no"])
        batch_op.create_unique_constraint("uq_users_employee_id", ["employee_id"])
        batch_op.create_index("ix_users_admission_no", ["admission_no"], unique=False)
        batch_op.create_index("ix_users_employee_id", ["employee_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_index("ix_users_employee_id")
        batch_op.drop_index("ix_users_admission_no")
        batch_op.drop_constraint("uq_users_employee_id", type_="unique")
        batch_op.drop_constraint("uq_users_admission_no", type_="unique")
        batch_op.alter_column("email", existing_type=sa.String(length=255), nullable=False)
        batch_op.drop_column("date_of_birth")
        batch_op.drop_column("employee_id")
        batch_op.drop_column("admission_no")
