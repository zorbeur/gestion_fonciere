"""adresse email verifiee

Revision ID: 8b1d3c7e2a90
Revises: f4ecd58604a3
Create Date: 2026-12-24

"""
from alembic import op
import sqlalchemy as sa


revision = '8b1d3c7e2a90'
down_revision = 'f4ecd58604a3'
branch_labels = None
depends_on = None


def upgrade():
    # Les comptes existants devront confirmer leur adresse, sauf les administrateurs
    op.add_column('utilisateur', sa.Column('email_verifie', sa.Boolean(), nullable=False,
                                           server_default=sa.false()))
    op.execute("UPDATE utilisateur SET email_verifie = 1 WHERE role = 'admin'")


def downgrade():
    op.drop_column('utilisateur', 'email_verifie')
