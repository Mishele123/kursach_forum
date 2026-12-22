"""Pin one comment per publication by its author."""
from alembic import op
import sqlalchemy as sa
revision = '0013'
down_revision = '0012'
branch_labels = depends_on = None


def upgrade():
    op.add_column('comments', sa.Column('is_pinned', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_index('uq_comments_post_pinned', 'comments', ['post_id'], unique=True,
                    postgresql_where=sa.text('is_pinned'))


def downgrade():
    op.drop_index('uq_comments_post_pinned', table_name='comments')
    op.drop_column('comments', 'is_pinned')
