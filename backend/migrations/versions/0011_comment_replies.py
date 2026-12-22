"""One-level replies to comments."""
from alembic import op
import sqlalchemy as sa
revision = '0011'
down_revision = '0010'
branch_labels = depends_on = None


def upgrade():
    op.add_column('comments', sa.Column('parent_id', sa.Integer(),
                                        sa.ForeignKey('comments.id', ondelete='CASCADE'), nullable=True))
    op.create_index('ix_comments_parent_id', 'comments', ['parent_id'])


def downgrade():
    op.drop_index('ix_comments_parent_id', table_name='comments')
    op.drop_column('comments', 'parent_id')
