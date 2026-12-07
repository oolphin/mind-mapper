"""Le jeu de démonstration des captures doit rester importable quand le format évolue."""

from app import transfer
from scripts import seed_vitrine


def test_jeu_de_demonstration_valide():
    for build in (seed_vitrine.datacenter, seed_vitrine.segmentation, seed_vitrine.rachat, seed_vitrine.wifi):
        data = transfer.parse(build())
        assert data.nodes and data.people
