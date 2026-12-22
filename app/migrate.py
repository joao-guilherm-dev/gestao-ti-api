"""Aplica as migrações antes de a API subir: `python -m app.migrate`."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

from app.config import get_settings
from app.database import make_engine

ROOT = Path(__file__).resolve().parent.parent


def run(url: str) -> bool:
    """Devolve False se o banco está à frente deste código (caso de rollback da imagem)."""
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.attributes["url"] = url
    engine = make_engine(url)
    with engine.connect() as conn:
        current = MigrationContext.configure(conn).get_current_revision()
    engine.dispose()
    known = {r.revision for r in ScriptDirectory.from_config(cfg).walk_revisions()}
    if current and current not in known:
        print(f"[migrate] banco na revisão {current}, mais nova que esta versão: nada a aplicar")
        return False
    command.upgrade(cfg, "head")
    return True


if __name__ == "__main__":
    run(get_settings().database_url)
