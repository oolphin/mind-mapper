"""Les identifiants de migration doivent tenir dans alembic_version.version_num (VARCHAR 32)."""

import re
from pathlib import Path

VERSIONS = Path(__file__).resolve().parent.parent / "alembic" / "versions"


def test_identifiants_courts_et_une_seule_tete():
    revs, downs = {}, set()
    for f in VERSIONS.glob("*.py"):
        text = f.read_text(encoding="utf-8")
        rev = re.search(r'^revision\s*=\s*"([^"]+)"', text, re.M).group(1)
        down = re.search(r'^down_revision\s*=\s*"?([^"\n]+)"?', text, re.M).group(1)
        assert len(rev) <= 32, f"{f.name} : identifiant de {len(rev)} caractères, PostgreSQL n'en garde que 32"
        revs[rev] = f.name
        if down != "None":
            downs.add(down)
    assert len(set(revs) - downs) == 1, f"plusieurs têtes : {sorted(set(revs) - downs)}"
