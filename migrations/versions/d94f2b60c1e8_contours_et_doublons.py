"""contour des parcelles et detection des doublons

Revision ID: d94f2b60c1e8
Revises: c3a7d15e9b42
Create Date: 2026-12-24

"""
import re
import unicodedata

from alembic import op
import sqlalchemy as sa


revision = 'd94f2b60c1e8'
down_revision = 'c3a7d15e9b42'
branch_labels = None
depends_on = None


def _normaliser(numero):
    """Copie figée de models.normaliser_numero : une migration ne dépend pas du code courant."""
    texte = re.sub('[°º]', 'o', unicodedata.normalize('NFKC', numero or '')).casefold()
    texte = unicodedata.normalize('NFKD', texte)
    texte = re.sub(r'\b(?:no?|num|numero)\b[\s.:]*(?=\d)|\b(?:no|n)(?=\d)', '', ''.join(
        c for c in texte if not unicodedata.combining(c)))
    texte = ''.join(c for c in texte if c.isalnum())
    texte = re.sub('^(?:titrefoncier|tf|acd|cpf|upid)(?=.*[0-9])', '', texte)[:100]
    return texte if any(c.isdigit() for c in texte) else None


def upgrade():
    op.add_column('bien', sa.Column('contour', sa.JSON(), nullable=True))
    op.add_column('bien', sa.Column('alertes_levees', sa.JSON(), nullable=True))
    op.add_column('bien', sa.Column('numero_normalise', sa.String(100), nullable=True))
    op.create_index('ix_bien_numero_normalise', 'bien', ['numero_normalise'])

    bien = sa.table('bien', sa.column('id', sa.Integer), sa.column('numero_titre', sa.String),
                    sa.column('numero_normalise', sa.String))
    connexion = op.get_bind()
    lignes = connexion.execute(sa.select(bien.c.id, bien.c.numero_titre).where(bien.c.numero_titre.isnot(None)))
    for id_, numero in lignes.fetchall():
        connexion.execute(bien.update().where(bien.c.id == id_).values(numero_normalise=_normaliser(numero)))


def downgrade():
    op.drop_index('ix_bien_numero_normalise', 'bien')
    op.drop_column('bien', 'numero_normalise')
    op.drop_column('bien', 'alertes_levees')
    op.drop_column('bien', 'contour')
