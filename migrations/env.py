from alembic import context
from flask import current_app

db = current_app.extensions["migrate"].db


def migrate(connection=None):
    options = dict(
        target_metadata=db.metadata, compare_type=True, render_as_batch=db.engine.dialect.name == "sqlite"
    )
    if connection is None:
        context.configure(url=db.engine.url, literal_binds=True, **options)
    else:
        context.configure(connection=connection, **options)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    migrate()
else:
    with db.engine.connect() as connection:
        migrate(connection)
