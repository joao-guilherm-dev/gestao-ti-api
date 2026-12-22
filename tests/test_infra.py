import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import migrate
from app.config import Settings
from app.database import Base, make_engine
from app.factory import create_app
from app.seed_demo import seed


@pytest.fixture
def url(tmp_path):
    return f"sqlite:///{(tmp_path / 'migrado.db').as_posix()}"


def test_migrations_match_models(url):
    assert migrate.run(url) is True
    engine = make_engine(url)
    with engine.connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn), Base.metadata) == []
    engine.dispose()


def test_old_image_starts_with_newer_database(url):
    """Rollback: a imagem antiga não pode quebrar por não conhecer a revisão do banco."""
    migrate.run(url)
    engine = make_engine(url)
    with engine.begin() as conn:
        conn.execute(text("UPDATE alembic_version SET version_num = '9999'"))
    engine.dispose()
    assert migrate.run(url) is False


@pytest.mark.parametrize("vazia", [None, ""])
def test_generated_admin_password_is_shown(settings, vazia, capsys):
    """ADMIN_PASSWORD="" (o que o compose envia) também precisa mostrar a senha gerada."""
    app = create_app(settings.model_copy(update={"admin_password": vazia}))
    Base.metadata.drop_all(app.state.engine)
    Base.metadata.create_all(app.state.engine)
    with TestClient(app):
        assert "Senha gerada:" in capsys.readouterr().out
    app.state.engine.dispose()


def test_panel_page(client):
    r = client.get("/painel")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]


def test_demo_seed_runs_once_and_never_in_production(app, client, settings, admin):
    seed(app.state.session_factory, settings)
    assert client.get("/dashboard", headers=admin).json()["resolved_30d"] > 0
    with pytest.raises(SystemExit):
        seed(app.state.session_factory, settings)
    prod = Settings(_env_file=None, environment="production", secret_key="x" * 40)
    with pytest.raises(SystemExit):
        seed(app.state.session_factory, prod)
