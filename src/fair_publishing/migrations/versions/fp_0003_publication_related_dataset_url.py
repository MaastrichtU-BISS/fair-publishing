"""The source page a Model cites for its training Dataset, when that Dataset was
imported from elsewhere and not published here.

Adds a nullable column to the registry. Existing entries cite no source page.
"""
import sqlalchemy as sa
from alembic import op

revision = "fp_0003_publication_related_dataset_url"
down_revision = "fp_0002_publication_creators"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("publications", sa.Column("related_dataset_url", sa.String(length=500), nullable=True))


def downgrade():
    with op.batch_alter_table("publications") as batch:
        batch.drop_column("related_dataset_url")
