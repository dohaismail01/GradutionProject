"""knowledge graph tables (kg_nodes, kg_edges) and, on PostgreSQL, pgvector lecture_chunks

Revision ID: g01_knowledge
Revises: 0001
Create Date: 2026-12-18
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'g01_knowledge'
down_revision = '0001'
branch_labels = None
depends_on = None

J = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql')


def upgrade() -> None:
    op.create_table('kg_nodes',
                    sa.Column('id', sa.String(120), primary_key=True),
                    sa.Column('type', sa.String(20), nullable=False, index=True),
                    sa.Column('name', sa.String(300), nullable=False),
                    sa.Column('synonyms', J, nullable=False),
                    sa.Column('props', J, nullable=False))
    op.create_table('kg_edges',
                    sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
                    sa.Column('source', sa.String(120), nullable=False, index=True),
                    sa.Column('target', sa.String(120), nullable=False, index=True),
                    sa.Column('type', sa.String(24), nullable=False, index=True),
                    sa.Column('props', J, nullable=False),
                    sa.Column('reviewed_by', sa.String(80)))
    if op.get_bind().dialect.name == 'postgresql':
        from pgvector.sqlalchemy import Vector

        op.execute('CREATE EXTENSION IF NOT EXISTS vector')
        op.create_table('lecture_chunks',
                        sa.Column('id', sa.String(64), primary_key=True),
                        sa.Column('embedder', sa.String(64), primary_key=True),
                        sa.Column('lecture', sa.String(80), nullable=False, index=True),
                        sa.Column('page', sa.Integer(), nullable=False),
                        sa.Column('text', sa.Text(), nullable=False),
                        sa.Column('embedding', Vector(), nullable=False))


def downgrade() -> None:
    if op.get_bind().dialect.name == 'postgresql':
        op.drop_table('lecture_chunks')
    op.drop_table('kg_edges')
    op.drop_table('kg_nodes')
