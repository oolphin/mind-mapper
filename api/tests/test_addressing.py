from app.addressing import Mapping, Subnet, check_mapping, overlapping_plans

SRV = Subnet("Serveurs", "192.168.10.0/24", "10.69.20.0/24", "10.69.20.1")
USR = Subnet("Utilisateurs", "192.168.1.0/24", "10.69.10.0/24", "10.69.10.1")


def test_conforme():
    m = Mapping("LYO-DC-01", "192.168.10.10", "10.69.20.10", SRV)
    assert check_mapping(m, [m]) == []


def test_doublon():
    a = Mapping("LYO-ERP-01", "192.168.10.20", "10.69.20.20", SRV)
    b = Mapping("LYO-FS-01", "192.168.10.25", "10.69.20.20", SRV)
    assert check_mapping(b, [a, b]) == ["doublon avec LYO-ERP-01"]


def test_hors_plan_et_ancienne_ip():
    m = Mapping("LYO-PRT-RDC", "192.168.2.200", "10.69.11.200", USR)
    assert check_mapping(m, [m]) == ["ancienne IP hors 192.168.1.0/24", "hors du plan 10.69.10.0/24"]


def test_passerelle_broadcast_invalide():
    assert "identique à la passerelle" in check_mapping(Mapping("X", "192.168.10.1", "10.69.20.1", SRV), [])
    assert "adresse réseau ou broadcast" in check_mapping(Mapping("X", "192.168.10.1", "10.69.20.255", SRV), [])
    assert check_mapping(Mapping("X", "192.168.10.1", "10.69.20.300", SRV), []) == ["nouvelle IP invalide"]


def test_chevauchement():
    autre = Subnet("Large", "192.168.0.0/16", "10.69.0.0/16")
    assert overlapping_plans([SRV, USR, autre]) == [("Serveurs", "Large"), ("Utilisateurs", "Large")]
