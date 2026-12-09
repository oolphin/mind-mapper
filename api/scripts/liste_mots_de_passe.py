"""Fabrique app/data/mots-de-passe-courants.gz à partir d'un clone de SecLists (licence MIT).

    git clone --depth 1 --filter=blob:none --sparse https://github.com/danielmiessler/SecLists.git
    cd SecLists && git sparse-checkout set Passwords/Common-Credentials
    python3 scripts/liste_mots_de_passe.py SecLists/Passwords/Common-Credentials app/data/mots-de-passe-courants.gz

Deux parties dans le fichier : « #exact » (mots de passe de 12 caractères et plus vus dans les
fuites) et « #base » (mots qui servent de point de départ aux mots de passe les plus courants).
"""

import gzip
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.passwords import base  # noqa: E402  (même calcul que la vérification)

# Listes complètes, pour les mots de passe longs vus tels quels
EXACT = (
    "Pwdb_top-1000000.txt",
    "xato-net-10-million-passwords-1000000.txt",
    "100k-most-used-passwords-NCSC.txt",
    "Language-Specific/French-common-password-list-top-20000.txt",
)
# Début des listes (les plus fréquents), pour les mots de base
BASES = (
    ("Pwdb_top-1000000.txt", 100_000),
    ("100k-most-used-passwords-NCSC.txt", None),
    ("Language-Specific/French-common-password-list-top-20000.txt", None),
    ("xato-net-10-million-passwords-1000000.txt", 50_000),
)


def read(src: Path, name: str, limit: int | None = None):
    with open(src / name, encoding="utf-8", errors="ignore") as f:
        for i, line in enumerate(f):
            if limit and i >= limit:
                break
            word = line.strip()
            if word:
                yield word


def main(src: Path, out: Path) -> None:
    exact: set[str] = set()
    bases: set[str] = set()
    for name in EXACT:
        exact.update(w.lower() for w in read(src, name) if 12 <= len(w) <= 64)
    for name, limit in BASES:
        for w in read(src, name, limit):
            b = base(w)
            if 4 <= len(b) <= 40:
                bases.add(b)
    data = "#exact\n" + "\n".join(sorted(exact)) + "\n#base\n" + "\n".join(sorted(bases)) + "\n"
    out.write_bytes(gzip.compress(data.encode(), 9, mtime=0))
    print(f"{len(exact)} mots de passe, {len(bases)} mots de base, {out.stat().st_size} octets")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
