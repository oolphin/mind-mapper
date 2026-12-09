"""Abonnements d'agenda (ICS) : création, contenu du flux, jeton révocable, droits relus à chaque lecture."""

from datetime import UTC, datetime

from app import calendar_ics

from .conftest import login


async def _people(client) -> dict[str, str]:
    return {p["display_name"]: p["id"] for p in (await client.get("/api/users")).json()}


async def _plan(pid, chef, h, ids):
    # Fenêtre de l'intervention : la chronologie part de là
    r = await chef.put(
        f"/api/projects/{pid}/window",
        json={"window_start": "2027-03-13T20:00:00Z", "window_end": "2027-03-14T06:00:00Z"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    phase = (
        await chef.post(
            f"/api/projects/{pid}/nodes", json={"parent_id": None, "kind": "phase", "title": "Bascule"}, headers=h
        )
    ).json()
    a = (
        await chef.post(
            f"/api/projects/{pid}/nodes",
            json={"parent_id": phase["id"], "kind": "tache", "title": "Couper le cœur, côté A; B"},
            headers=h,
        )
    ).json()
    r = await chef.patch(
        f"/api/projects/{pid}/nodes/{a['id']}",
        json={"start_at": "2027-03-13T21:00:00Z", "duration_min": 90, "version": a["version"]},
        headers=h,
    )
    assert r.status_code == 200, r.text
    m = (
        await chef.post(
            f"/api/projects/{pid}/nodes",
            json={"parent_id": phase["id"], "kind": "jalon", "title": "Go / No go"},
            headers=h,
        )
    ).json()
    assert (
        await chef.put(f"/api/projects/{pid}/nodes/{a['id']}/assignees/{ids['tech']}", headers=h)
    ).status_code == 200
    return phase, a, m


def _events(text: str) -> list[dict[str, str]]:
    # Lignes repliées (RFC 5545) recollées avant lecture
    text = text.replace("\r\n ", "")
    out, cur = [], None
    for line in text.split("\r\n"):
        if line == "BEGIN:VEVENT":
            cur = {}
        elif line == "END:VEVENT":
            out.append(cur)
            cur = None
        elif cur is not None and ":" in line:
            k, v = line.split(":", 1)
            cur.setdefault(k.split(";")[0], v)
    return out


async def test_flux_de_mes_taches(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    ids = await _people(chef)
    _, a, _ = await _plan(pid, chef, h, ids)

    tech, csrf_t = await login("tech")
    ht = {"X-CSRF-Token": csrf_t}
    listing = (await tech.get("/api/me/calendars")).json()
    assert listing["items"] == [] and [p["code"] for p in listing["projects"]] == ["LYO-REIP"]
    r = await tech.post("/api/me/calendars", json={"name": "Mes tâches", "options": {"alarm": 15}}, headers=ht)
    assert r.status_code == 201, r.text
    feed = r.json()
    assert feed["path"].startswith("/api/calendar/") and feed["path"].endswith(".ics")
    # Le jeton n'est plus jamais montré ensuite
    assert "path" not in (await tech.get("/api/me/calendars")).json()["items"][0]

    # Le flux se lit sans session (agenda externe)
    anon = chef.__class__(transport=chef._transport, base_url="http://test")
    r = await anon.get(feed["path"])
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/calendar")
    body = r.text
    assert body.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0") and body.endswith("END:VCALENDAR\r\n")
    assert all(len(line.encode()) <= 75 for line in body.split("\r\n"))
    ev = _events(body)
    assert len(ev) == 1  # seule la tâche confiée au technicien
    e = ev[0]
    assert e["UID"] == f"{a['id']}@mind-mapper"
    assert e["DTSTART"] == "20270313T210000Z" and e["DTEND"] == "20270313T223000Z"
    assert e["SUMMARY"] == "[LYO-REIP] Couper le cœur\\, côté A\\; B"
    assert "Bascule" in e["DESCRIPTION"] and "TRIGGER:-PT15M" in body
    assert (await tech.get("/api/me/calendars")).json()["items"][0]["last_used_at"]

    # Renouveler : l'ancienne adresse ne marche plus
    r = await tech.post(f"/api/me/calendars/{feed['id']}/renew", headers=ht)
    new_path = r.json()["path"]
    assert new_path != feed["path"]
    assert (await anon.get(feed["path"])).status_code == 404
    assert (await anon.get(new_path)).status_code == 200

    # Le technicien quitte l'intervention : le flux se vide
    assert (await chef.delete(f"/api/projects/{pid}/members/{ids['tech']}", headers=h)).status_code in (200, 204)
    assert _events((await anon.get(new_path)).text) == []

    # Un autre ne touche pas à mon abonnement ; révoquer coupe l'accès
    assert (await chef.delete(f"/api/me/calendars/{feed['id']}", headers=h)).status_code == 404
    assert (await tech.delete(f"/api/me/calendars/{feed['id']}", headers=ht)).status_code == 204
    assert (await anon.get(new_path)).status_code == 404
    assert (await anon.get("/api/calendar/pas-un-jeton!.ics")).status_code == 404


async def test_flux_d_une_intervention(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    ids = await _people(chef)
    _, a, m = await _plan(pid, chef, h, ids)

    r = await chef.post(
        "/api/me/calendars",
        json={"name": "Lyon", "scope": "project", "project_id": str(pid), "options": {"done": False}},
        headers=h,
    )
    assert r.status_code == 201, r.text
    path = r.json()["path"]
    anon = chef.__class__(transport=chef._transport, base_url="http://test")
    ev = {e["UID"]: e for e in _events((await anon.get(path)).text)}
    # Tâche, jalon (placé par la chronologie) et fenêtre d'intervention ; la phase n'est pas reprise
    assert f"{a['id']}@mind-mapper" in ev and f"{m['id']}@mind-mapper" in ev
    assert f"{pid}-fenetre@mind-mapper" in ev
    assert ev[f"{pid}-fenetre@mind-mapper"]["DTSTART"] == "20270313T200000Z"
    assert ev[f"{m['id']}@mind-mapper"]["SUMMARY"].startswith("◆ ")
    assert ev[f"{m['id']}@mind-mapper"]["TRANSP"] == "TRANSPARENT"
    assert len(ev) == 3

    # Tâche terminée : retirée puisque l'abonnement ne garde pas les tâches finies
    a2 = (await chef.get(f"/api/projects/{pid}/nodes")).json()
    cur = next(n for n in a2 if n["id"] == a["id"])
    r = await chef.patch(
        f"/api/projects/{pid}/nodes/{a['id']}", json={"status": "termine", "version": cur["version"]}, headers=h
    )
    assert r.status_code == 200, r.text
    assert f"{a['id']}@mind-mapper" not in {e["UID"] for e in _events((await anon.get(path)).text)}

    # Intervention dont on n'est pas membre : refusée à la création
    ext, csrf_e = await login("externe")
    r = await ext.post(
        "/api/me/calendars",
        json={"name": "x", "scope": "project", "project_id": str(pid)},
        headers={"X-CSRF-Token": csrf_e},
    )
    assert r.status_code == 422


def test_ecriture_ics():
    assert calendar_ics.escape("a,b;c\\d\ne") == "a\\,b\\;c\\\\d\\ne"
    long = "DESCRIPTION:" + "é" * 100
    folded = calendar_ics.fold(long)
    assert all(len(x.encode()) <= 75 for x in folded.split("\r\n"))
    assert folded.replace("\r\n ", "") == long
    text = calendar_ics.render("Test", [], now=datetime(2027, 1, 1, tzinfo=UTC))
    assert "X-WR-CALNAME:Test" in text and "PRODID:-//LAB-INF0//Mind Mapper//FR" in text
