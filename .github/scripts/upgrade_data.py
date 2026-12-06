"""Données de test pour la montée de version (lancé par la CI dans le conteneur).

  upgrade_data.py create DOMAINE PORT MOT_DE_PASSE_PROVISOIRE   avec l'ancienne version
  upgrade_data.py verify DOMAINE PORT                           après la mise à jour

N'utilise que les routes présentes dans l'ancienne version.
"""

import http.cookiejar
import json
import ssl
import sys
import urllib.error
import urllib.request

mode, domain, port = sys.argv[1], sys.argv[2], sys.argv[3]
EMAIL, NEW = "admin@mm.test", "Ci-donnees-avant-maj-2026"
base = f"https://{domain}:{port}/api"
ctx = ssl.create_default_context()
for path in (
    "/var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt",
    "/etc/ssl/mind-mapper/fullchain.pem",
):
    try:
        ctx.load_verify_locations(path)
    except OSError:
        pass
opener = urllib.request.build_opener(
    urllib.request.HTTPSHandler(context=ctx), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
)
csrf = ""


def call(method, path, body=None, expect=200):
    global csrf
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, method=method, data=data)
    req.add_header("Content-Type", "application/json")
    if csrf:
        req.add_header("X-CSRF-Token", csrf)
    try:
        with opener.open(req, timeout=20) as r:
            code, out = r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        code, out = e.code, json.loads(e.read() or b"null")
    assert code == expect, f"{method} {path} : {code} au lieu de {expect} : {out}"
    if isinstance(out, dict) and "csrf_token" in out:
        csrf = out["csrf_token"]
    return out


if mode == "create":
    call("POST", "/auth/login", {"email": EMAIL, "password": sys.argv[4]})
    call("POST", "/auth/password", {"current_password": sys.argv[4], "new_password": NEW})
    p = call(
        "POST", "/projects", {"code": "DONNEES-MAJ", "title": "Intervention créée avant la mise à jour"}, expect=201
    )
    phase = call(
        "POST", f"/projects/{p['id']}/nodes", {"parent_id": None, "kind": "phase", "title": "Phase A"}, expect=201
    )
    tasks = [
        call(
            "POST",
            f"/projects/{p['id']}/nodes",
            {"parent_id": phase["id"], "kind": "tache", "title": f"Tâche {i}"},
            expect=201,
        )
        for i in range(3)
    ]
    tech = call("POST", "/admin/users", {"email": "tech@mm.test", "display_name": "Technicien"}, expect=201)
    # Affectation à l'ancienne (une seule personne par tâche) : doit devenir la responsable après la mise à jour
    call(
        "PATCH",
        f"/projects/{p['id']}/nodes/{tasks[0]['id']}",
        {"version": tasks[0]["version"], "user_id": tech["user"]["id"]},
    )
    print("données créées")
else:
    call("POST", "/auth/login", {"email": EMAIL, "password": NEW})
    projects = [p for p in call("GET", "/projects") if p["code"] == "DONNEES-MAJ"]
    assert len(projects) == 1, projects
    nodes = call("GET", f"/projects/{projects[0]['id']}/nodes")
    assert sorted(n["title"] for n in nodes) == ["Phase A", "Tâche 0", "Tâche 1", "Tâche 2"], nodes
    tech = next(u for u in call("GET", "/admin/users") if u["email"] == "tech@mm.test")
    t0 = next(n for n in nodes if n["title"] == "Tâche 0")
    if "assignees" in t0:  # versions avec plusieurs personnes par tâche
        assert t0["assignees"] == [{"user_id": tech["id"], "is_lead": True}], t0
    print("données intactes :", projects[0]["title"], f"({len(nodes)} nœuds)")
