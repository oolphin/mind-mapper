"""Données de démonstration pour un poste de développement. Ne jamais lancer en production.

Crée les tables si besoin (sans Alembic), puis un projet « Re-IP du site de Lyon » et quatre comptes :
chef@demo.fr, tech@demo.fr, lecteur@demo.fr et admin@demo.fr (administrateur, non membre du projet),
tous avec le mot de passe passé en argument.

    python -m scripts.seed_demo "un-mot-de-passe-long"
"""

import asyncio
import sys

from app.db import Base, SessionLocal, engine
from app.models import (
    Asset,
    AssetKind,
    ChecklistItem,
    IpMapping,
    NodeKind,
    NodeStatus,
    PlanNode,
    Project,
    ProjectMember,
    ProjectRole,
    SubnetPlan,
    User,
)
from app.security import hash_password

PLAN = [
    (
        "Préparation",
        [
            (
                "Inventaire et audit de l'existant",
                "termine",
                ["Export ARP et MAC", "Relevé des IP fixes"],
                [True, True],
            ),
            ("Matrice de flux firewall", "en_cours", ["Flux recensés", "Relecture sécurité"], [True, False]),
        ],
    ),
    (
        "Cœur de réseau",
        [
            ("Sauvegarde des configurations", "a_faire", ["Switchs", "Routeur et firewall"], [False, False]),
            ("Bascule du routage", "a_faire", ["Routes mises à jour", "Ping inter-VLAN"], [False, False]),
        ],
    ),
    (
        "Recette et supervision",
        [
            ("Mise en supervision", "a_faire", ["Hôtes mis à jour dans Zabbix"], [False]),
            ("Recette avec le client", "a_faire", ["PV signé"], [False]),
        ],
    ),
]


async def main(password: str) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with SessionLocal() as db:
        users = {
            r: User(email=f"{r}@demo.fr", display_name=r.capitalize(), password_hash=hash_password(password))
            for r in ("chef", "tech", "lecteur", "admin")
        }
        users["admin"].is_admin = True
        db.add_all(users.values())
        p = Project(code="LYO-REIP", title="Re-IP du site de Lyon")
        db.add(p)
        await db.flush()
        roles = {"chef": ProjectRole.chef_projet, "tech": ProjectRole.technicien, "lecteur": ProjectRole.lecteur}
        db.add_all(ProjectMember(project_id=p.id, user_id=users[r].id, role=role) for r, role in roles.items())

        root = PlanNode(
            project_id=p.id,
            kind=NodeKind.jalon,
            title="Re-IP du site de Lyon",
            is_key_point=True,
            status=NodeStatus.en_cours,
        )
        db.add(root)
        await db.flush()
        for i, (phase, tasks) in enumerate(PLAN):
            ph = PlanNode(project_id=p.id, parent_id=root.id, position=i, kind=NodeKind.phase, title=phase)
            db.add(ph)
            await db.flush()
            for j, (title, st, items, done) in enumerate(tasks):
                t = PlanNode(
                    project_id=p.id,
                    parent_id=ph.id,
                    position=j,
                    kind=NodeKind.tache,
                    title=title,
                    status=NodeStatus(st),
                )
                db.add(t)
                await db.flush()
                db.add_all(
                    ChecklistItem(node_id=t.id, position=k, label=lab, is_done=d)
                    for k, (lab, d) in enumerate(zip(items, done, strict=True))
                )

        srv = SubnetPlan(
            project_id=p.id,
            label="Serveurs",
            old_cidr="192.168.10.0/24",
            new_cidr="10.69.20.0/24",
            new_gateway="10.69.20.1",
        )
        db.add(srv)
        await db.flush()
        for host, old, new in [
            ("LYO-DC-01", "192.168.10.10", "10.69.20.10"),
            ("LYO-ERP-01", "192.168.10.20", "10.69.20.20"),
            ("LYO-FS-01", "192.168.10.25", "10.69.20.21"),
        ]:
            a = Asset(project_id=p.id, hostname=host, kind=AssetKind.serveur)
            db.add(a)
            await db.flush()
            db.add(IpMapping(project_id=p.id, asset_id=a.id, subnet_plan_id=srv.id, old_ip=old, new_ip=new))
        await db.commit()
    print("Données de démonstration créées.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    asyncio.run(main(sys.argv[1]))
