import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import cli
from app.db import Base
from app.models import User
from app.security import verify_password


@pytest.fixture
async def maker(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    m = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(cli, "SessionLocal", m)
    yield m
    await engine.dispose()


def _temp(out: str) -> str:
    return next(line.split("=", 1)[1] for line in out.splitlines() if line.startswith("ADMIN_TEMP_PASSWORD="))


async def test_bootstrap_redonne_un_mot_de_passe_tant_qu_il_n_a_pas_servi(maker, capsys):
    await cli.bootstrap_admin("admin@mm.lan", "Administrateur")
    first = _temp(capsys.readouterr().out)

    # Installation interrompue avant l'affichage : la relance en génère un autre
    await cli.bootstrap_admin("admin@mm.lan", "Administrateur")
    second = _temp(capsys.readouterr().out)
    assert second != first
    async with maker() as db:
        admin = (await db.execute(select(User))).scalar_one()
        assert verify_password(second, admin.password_hash) and admin.must_change_password
        # Double authentification à configurer juste après le nouveau mot de passe
        assert admin.must_enroll_mfa and admin.mfa_required

        # Une fois le mot de passe choisi, plus rien n'est touché
        admin.must_change_password = False
        await db.commit()
    await cli.bootstrap_admin("admin@mm.lan", "Administrateur")
    assert "ADMIN_TEMP_PASSWORD" not in capsys.readouterr().out

    await cli.reset_admin("admin@mm.lan")
    assert _temp(capsys.readouterr().out)
    async with maker() as db:
        assert (await db.execute(select(User))).scalar_one().must_change_password
