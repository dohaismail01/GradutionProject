"""lecture_image table (lecture image store) and kg_nodes.lecture_id

Revision ID: g02_lecture_images
Revises: g01_knowledge
Create Date: 2026-12-18
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'g02_lecture_images'
down_revision = 'g01_knowledge'
branch_labels = None
depends_on = None

J = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql')


def upgrade() -> None:
    op.create_table('lecture_image',
                    sa.Column('id', sa.String(64), primary_key=True),
                    sa.Column('sha256', sa.String(64), nullable=False, index=True),
                    sa.Column('lecture_id', sa.String(80), nullable=False, index=True),
                    sa.Column('page', sa.Integer(), nullable=False),
                    sa.Column('bbox', J, nullable=False),
                    sa.Column('file_path', sa.String(300), nullable=False),
                    sa.Column('width', sa.Integer(), nullable=False),
                    sa.Column('height', sa.Integer(), nullable=False),
                    sa.Column('modality', sa.String(20), nullable=False, index=True),
                    sa.Column('view', sa.String(120)),
                    sa.Column('caption', sa.Text()),
                    sa.Column('findings', sa.Text()),
                    sa.Column('source_type', sa.String(20), nullable=False),
                    sa.Column('license', sa.String(200)),
                    sa.Column('verified_by', sa.String(80)),
                    sa.Column('verified_at', sa.String(40)),
                    sa.Column('shows', J, nullable=False),
                    sa.Column('investigation', sa.String(120)),
                    sa.Column('case_use', J, nullable=False))
    if op.get_bind().dialect.name == 'postgresql':
        from pgvector.sqlalchemy import Vector

        op.add_column('lecture_image', sa.Column('text_embedding', Vector()))
    with op.batch_alter_table('kg_nodes') as b:
        b.add_column(sa.Column('lecture_id', sa.String(80)))
        b.create_index('ix_kg_nodes_lecture_id', ['lecture_id'])


def downgrade() -> None:
    with op.batch_alter_table('kg_nodes') as b:
        b.drop_index('ix_kg_nodes_lecture_id')
        b.drop_column('lecture_id')
    op.drop_table('lecture_image')
