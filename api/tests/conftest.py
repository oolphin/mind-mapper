import os

os.environ["MM_DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["MM_COOKIE_SECURE"] = "false"
# Les rapports planifiés sont déclenchés à la main dans les tests (scheduled.tick).
os.environ["MM_SCHEDULER"] = "false"

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.db import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Project, ProjectMember, ProjectRole, SubnetPlan, User  # noqa: E402
from app.security import hash_password  # noqa: E402

PASSWORD = "Correct-horse-battery-7"  # noqa: S105


@pytest.fixture
async def ctx():
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async def _db():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_db] = _db
    async with maker() as db:
        users = {
            r: User(email=f"{r}@exemple.fr", display_name=r, password_hash=hash_password(PASSWORD))
            for r in ("chef", "tech", "lecteur", "externe", "admin")
        }
        users["admin"].is_admin = True
        db.add_all(users.values())
        project = Project(code="LYO-REIP", title="Re-IP du site de Lyon")
        db.add(project)
        await db.flush()
        db.add_all(
            [
                ProjectMember(project_id=project.id, user_id=users["chef"].id, role=ProjectRole.chef_projet),
                ProjectMember(project_id=project.id, user_id=users["tech"].id, role=ProjectRole.technicien),
                ProjectMember(project_id=project.id, user_id=users["lecteur"].id, role=ProjectRole.lecteur),
            ]
        )
        plan = SubnetPlan(
            project_id=project.id,
            label="Serveurs",
            old_cidr="192.168.10.0/24",
            new_cidr="10.69.20.0/24",
            new_gateway="10.69.20.1",
        )
        db.add(plan)
        await db.commit()
        ids = {"project": project.id, "plan": plan.id}
    yield ids
    app.dependency_overrides.clear()
    await engine.dispose()


async def login(who: str, password: str = PASSWORD) -> tuple[AsyncClient, str]:
    client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    email = who if "@" in who else f"{who}@exemple.fr"
    r = await client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return client, r.json()["csrf_token"]


@pytest.fixture(autouse=True)
def _limiteur_vide():
    """Le limiteur de débit est en mémoire et partagé : chaque test repart de zéro."""
    from app.middleware import limiter

    limiter.reset()
    yield
    limiter.reset()
