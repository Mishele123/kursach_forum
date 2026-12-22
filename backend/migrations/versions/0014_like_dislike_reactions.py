"""Restrict comment reactions to like and dislike, one per user and comment."""
from alembic import op
import sqlalchemy as sa
revision = '0014'
down_revision = '0013'
branch_labels = depends_on = None


def upgrade():
    op.execute("DELETE FROM comment_reactions WHERE reaction NOT IN ('like', 'dislike')")
    op.drop_constraint('ck_comment_reactions_type', 'comment_reactions', type_='check')
    op.create_check_constraint('ck_comment_reactions_type', 'comment_reactions',
                               "reaction IN ('like', 'dislike')")
    op.create_unique_constraint('uq_comment_reactions_comment_user', 'comment_reactions',
                                ['comment_id', 'user_id'])


def downgrade():
    op.drop_constraint('uq_comment_reactions_comment_user', 'comment_reactions', type_='unique')
    op.drop_constraint('ck_comment_reactions_type', 'comment_reactions', type_='check')
    op.execute("DELETE FROM comment_reactions WHERE reaction NOT IN ('like', 'heart', 'fire', 'laugh')")
    op.create_check_constraint('ck_comment_reactions_type', 'comment_reactions',
                               "reaction IN ('like', 'heart', 'fire', 'laugh')")
