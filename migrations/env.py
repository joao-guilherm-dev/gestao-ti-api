from alembic import context

import app.models  # noqa: F401  (registra as tabelas)
from app.config import get_settings
from app.database import Base, make_engine

url = context.config.attributes.get("url") or get_settings().database_url
engine = make_engine(url)
with engine.connect() as conn:
    context.configure(
        connection=conn, target_metadata=Base.metadata, render_as_batch=url.startswith("sqlite")
    )
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
