"""Reactions to comments."""
from alembic import op
import sqlalchemy as sa
revision = '0012'
down_revision = '0011'
branch_labels = depends_on = None


def upgrade():
    op.create_table('comment_reactions',
        sa.Column('comment_id', sa.Integer(), sa.ForeignKey('comments.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('reaction', sa.String(16), primary_key=True),
        sa.CheckConstraint("reaction IN ('like', 'heart', 'fire', 'laugh')", name='ck_comment_reactions_type'))
    op.create_index('ix_comment_reactions_user_id', 'comment_reactions', ['user_id'])


def downgrade():
    op.drop_table('comment_reactions')
