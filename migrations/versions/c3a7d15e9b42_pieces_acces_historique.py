"""pieces justificatives, acces au dossier, historique et motif de refus

Revision ID: c3a7d15e9b42
Revises: 8b1d3c7e2a90
Create Date: 2026-12-24

"""
from alembic import op
import sqlalchemy as sa


revision = 'c3a7d15e9b42'
down_revision = '8b1d3c7e2a90'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('bien', sa.Column('motif_refus', sa.Text(), nullable=True))
    op.create_table(
        'document',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('bien_id', sa.Integer(), sa.ForeignKey('bien.id', ondelete='CASCADE'), nullable=False),
        sa.Column('type', sa.String(20), nullable=False),
        sa.Column('nom', sa.String(150), nullable=False),
        sa.Column('fichier', sa.String(50), nullable=False),
        sa.Column('taille', sa.Integer(), nullable=False),
        sa.Column('empreinte', sa.String(64), nullable=False),
        sa.Column('date_ajout', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('fichier'),
    )
    op.create_index('ix_document_bien_id', 'document', ['bien_id'])
    op.create_table(
        'acces_dossier',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('bien_id', sa.Integer(), sa.ForeignKey('bien.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('utilisateur.id', ondelete='CASCADE'), nullable=False),
        sa.Column('statut', sa.String(20), nullable=False),
        sa.Column('date_demande', sa.DateTime(), nullable=False),
        sa.Column('date_decision', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('bien_id', 'user_id', name='uq_acces_bien_user'),
    )
    op.create_index('ix_acces_dossier_user_id', 'acces_dossier', ['user_id'])
    op.create_table(
        'evenement',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('bien_id', sa.Integer(), nullable=False),
        sa.Column('bien_titre', sa.String(100), nullable=False),
        sa.Column('action', sa.String(30), nullable=False),
        sa.Column('details', sa.Text(), nullable=True),
        sa.Column('auteur_id', sa.Integer(), nullable=True),
        sa.Column('auteur_nom', sa.String(100), nullable=False),
        sa.Column('auteur_role', sa.String(50), nullable=False),
        sa.Column('date', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_evenement_bien_id', 'evenement', ['bien_id'])
    op.create_index('ix_evenement_date', 'evenement', ['date'])


def downgrade():
    # Irréversible pour les données : pièces, accès et historique sont perdus
    op.drop_table('evenement')
    op.drop_table('acces_dossier')
    op.drop_table('document')
    op.drop_column('bien', 'motif_refus')
