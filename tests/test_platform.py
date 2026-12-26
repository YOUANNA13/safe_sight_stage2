"""Security, company isolation and existing features, through the real API. Run: python -m pytest tests"""
import base64
import io
import json
import os
import tempfile
import time
from pathlib import Path

import pytest
from PIL import Image

TMP = Path(tempfile.mkdtemp(prefix="safesight_test_"))
os.environ.update(SAFESIGHT_DEMO="1", SAFESIGHT_DB=str(TMP / "t.db"), SAFESIGHT_SNAPSHOTS=str(TMP / "snap"),
                  SAFESIGHT_DETECT="0", SAFESIGHT_TRANSLATE="0", SAFESIGHT_SERVE_FRONTEND="1",
                  SAFESIGHT_INGEST_KEY="legacy-key-for-tests")
os.environ.pop("SAFESIGHT_DEMO_PASSWORD", None)

from fastapi.testclient import TestClient  # noqa: E402
from starlette.websockets import WebSocketDisconnect  # noqa: E402

from api import main, tenancy  # noqa: E402

client = TestClient(main.app)
PASSWORDS = json.loads((TMP / "demo_accounts.local.json").read_text(encoding="utf-8"))["accounts"]
NOW = "2026-01-05T10:00:00Z"


@pytest.fixture(autouse=True)
def fresh_limits():
    for limiter in (main.auth.account_limit, main.auth.spread_limit, main.auth.address_limit, main.reset_limit):
        limiter.hits.clear()


def manager(name="nile.manager"):
    r = client.post("/api/auth/login", json={"email": name, "password": PASSWORDS[name]})
    assert r.status_code == 200, r.text
    return r.json()


def worker(company="NILE", employee="1025"):
    r = client.post("/api/auth/worker/login", json={"company": company, "employee_id": employee,
                                                    "password": PASSWORDS[f"{company} / {employee}"]})
    assert r.status_code == 200, r.text
    return r.json()


def h(session):
    return {"Authorization": "Bearer " + session["token"]}


def key_for(code):
    with main.db() as conn:
        return {"X-API-Key": tenancy.new_ingest_key(
            conn, conn.execute("SELECT id FROM companies WHERE code = ?", (code,)).fetchone()[0])}


def jpeg():
    buf = io.BytesIO()
    Image.new("RGB", (200, 100), "gray").save(buf, "JPEG")
    return buf.getvalue()


# ---------------- signing in ----------------

def test_worker_and_manager_login():
    w, m = worker(), manager()
    assert w["user"]["role"] == "worker" and w["user"]["employee_id"] == "1025" and w["user"]["company"]["code"] == "NILE"
    assert m["user"]["role"] == "project_manager" and "manage_users" in m["user"]["permissions"]
    assert client.post("/api/auth/login", json={"email": "MANAGER@nile.test", "password": PASSWORDS["nile.manager"]}).status_code == 200
    assert "hash" not in json.dumps([w, m])


@pytest.mark.parametrize("body", [
    {"company": "NILE", "employee_id": "1025", "password": "1025"},
    {"company": "NILE", "employee_id": "1025", "password": ""},
    {"company": "DELTA", "employee_id": "1025", "password": "x"},
    {"company": "NILE", "employee_id": "9999", "password": "x"}])
def test_bad_worker_login_gives_one_answer(body):
    r = client.post("/api/auth/worker/login", json=body)
    assert r.status_code == 401 and r.json() == {"detail": "Wrong sign-in details"}


def test_worker_password_is_required_and_company_must_match():
    assert client.post("/api/auth/worker/login", json={"company": "NILE", "employee_id": "1025"}).status_code == 422
    r = client.post("/api/auth/worker/login", json={"company": "DELTA", "employee_id": "1025",
                                                    "password": PASSWORDS["NILE / 1025"]})
    assert r.status_code == 401


def test_company_list_shows_only_demo_names():
    r = client.get("/api/auth/companies")
    assert r.status_code == 200 and {c["code"] for c in r.json()} == {"NILE", "DELTA"}
    assert all(set(c) == {"code", "name"} for c in r.json())


def test_manager_must_choose_their_own_company():
    def sign_in(company):
        return client.post("/api/auth/login", json={"email": "nile.manager", "password": PASSWORDS["nile.manager"],
                                                    "company": company})
    ok = sign_in("nile")
    assert ok.status_code == 200 and ok.json()["user"]["company"]["code"] == "NILE"
    for wrong in ("DELTA", "NOPE", ""):
        r = sign_in(wrong)
        assert r.status_code == 401 and r.json() == {"detail": "Wrong sign-in details"}


def test_changing_the_company_does_not_get_around_the_attempt_limit():
    codes = [client.post("/api/auth/login", json={"email": "nile.hse", "password": "x", "company": c}).status_code
             for c in ("NILE", "DELTA", "NILE", "DELTA", "NOPE", "NILE")]
    assert codes == [401] * 5 + [429]


def test_accounts_only_work_on_their_own_form():
    r = client.post("/api/auth/worker/login", json={"company": "NILE", "employee_id": "nile.manager",
                                                    "password": PASSWORDS["nile.manager"]})
    assert r.status_code == 401
    r = client.post("/api/auth/login", json={"email": "1025", "password": PASSWORDS["NILE / 1025"], "company": "NILE"})
    assert r.status_code == 401


def test_repeated_wrong_passwords_are_blocked():
    for _ in range(5):
        assert client.post("/api/auth/login", json={"email": "nile.hse", "password": "wrong"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": "nile.hse", "password": PASSWORDS["nile.hse"]})
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0
    manager()  # another account still works


def test_nothing_usable_is_stored():
    s = manager()
    with main.db() as conn:
        dump = "\n".join(conn.iterdump())
    assert s["token"] not in dump and s["refresh_token"] not in dump
    assert not any(p in dump for p in PASSWORDS.values())


# ---------------- sessions ----------------

def test_access_token_expires_and_refresh_continues():
    s = worker()
    with main.db() as conn:
        conn.execute("UPDATE auth_sessions SET access_expires = ?", (int(time.time()) - 1,))
    assert client.get("/api/me/profile", headers=h(s)).status_code == 401
    new = client.post("/api/auth/refresh", json={"refresh_token": s["refresh_token"]}).json()
    assert client.get("/api/me/profile", headers=h(new)).status_code == 200


def test_reused_refresh_token_ends_the_session():
    s = worker()
    new = client.post("/api/auth/refresh", json={"refresh_token": s["refresh_token"]}).json()
    assert client.post("/api/auth/refresh", json={"refresh_token": s["refresh_token"]}).status_code == 401
    assert client.get("/api/me/profile", headers=h(new)).status_code == 401
    assert client.post("/api/auth/refresh", json={"refresh_token": new["refresh_token"]}).status_code == 401


def test_logout_ends_both_tokens():
    s = manager()
    client.post("/api/auth/logout", headers=h(s))
    assert client.get("/api/auth/me", headers=h(s)).status_code == 401
    assert client.post("/api/auth/refresh", json={"refresh_token": s["refresh_token"]}).status_code == 401


# ---------------- roles ----------------

STAFF_GETS = ["/api/company", "/api/users", "/api/workers", "/api/workers/1", "/api/cameras", "/api/zones", "/api/alerts",
              "/api/events", "/api/statistics", "/api/analytics", "/api/incidents", "/api/incidents/1/report.pdf",
              "/api/live/cameras", "/api/activity", "/api/bi-report"]
WORKER_GETS = ["/api/me/profile", "/api/me/violations"]


@pytest.mark.parametrize("path", STAFF_GETS)
def test_staff_pages_are_closed_to_workers_and_strangers(path):
    assert client.get(path).status_code == 401
    assert client.get(path, headers=h(worker())).status_code == 403


@pytest.mark.parametrize("path", WORKER_GETS)
def test_worker_pages_are_closed_to_managers_and_strangers(path):
    assert client.get(path).status_code == 401
    assert client.get(path, headers=h(manager())).status_code == 403


def test_every_endpoint_needs_an_account():
    """A new endpoint without a permission check fails here."""
    public = {"/api/translate", "/api/auth/login", "/api/auth/worker/login", "/api/auth/refresh", "/api/auth/logout",
              "/api/auth/forgot-password", "/api/auth/reset-password", "/api/auth/companies", "/api/health"}
    checked = 0
    for path, methods in client.get("/openapi.json").json()["paths"].items():
        if path in public:
            continue
        for method in methods:
            url = path.replace("{file}", "x").replace("{", "").replace("}", "")
            url = "/".join("1" if part.endswith("_id") else part for part in url.split("/"))
            r = client.request(method, url, json={} if method != "get" else None)
            assert r.status_code in (401, 403), (method, path, r.status_code)
            checked += 1
    assert checked > 30


def test_worker_cannot_change_anything_of_the_company():
    w = h(worker())
    alert = client.get("/api/alerts", headers=h(manager())).json()[0]["alert_id"]
    assert client.patch(f"/api/alerts/{alert}", headers=w, json={"status": "resolved"}).status_code == 403
    assert client.post(f"/api/alerts/{alert}/ack", headers=w).status_code == 403
    assert client.post("/api/demo/scenarios", headers=w, json={"scenario": "missing_vest"}).status_code == 403
    assert client.post("/api/users", headers=w, json={"name": "x", "email": "x@x.co", "role": "hse"}).status_code == 403
    hse = h(manager("nile.hse"))
    assert client.post("/api/users", headers=hse, json={"name": "x", "email": "x@x.co", "role": "hse"}).status_code == 403


# ---------------- companies ----------------

def test_managers_see_only_their_company():
    nile, delta = h(manager()), h(manager("delta.manager"))
    for path, field in (("/api/workers", "id"), ("/api/alerts?limit=500", "alert_id"), ("/api/zones", "id"),
                        ("/api/users", "id"), ("/api/incidents", "id"), ("/api/events?from=2020-01-01&to=2099-01-01", "event_id")):
        a = {x[field] for x in client.get(path, headers=nile).json()}
        b = {x[field] for x in client.get(path, headers=delta).json()}
        assert a and b and not a & b, path
    names = [c["name"] for c in client.get("/api/cameras", headers=delta).json()]
    assert "Press line" in names and "Main gate" not in names


def test_other_companys_ids_look_missing():
    nile, delta = h(manager()), h(manager("delta.manager"))
    alert = client.get("/api/alerts", headers=nile).json()[0]
    person = client.get("/api/workers", headers=nile).json()[0]["id"]
    zone = client.get("/api/zones", headers=nile).json()[0]["id"]
    user = client.get("/api/users", headers=nile).json()[1]["id"]
    role = client.get("/api/company", headers=nile).json()["job_roles"][0]["id"]
    incident = client.get("/api/incidents", headers=nile).json()[0]["id"]
    own_alert = client.get("/api/alerts", headers=delta).json()[0]["alert_id"]
    polygon = [[0, 0], [1, 0], [1, 1]]
    for method, path, body in (
            ("GET", f"/api/alerts/{alert['alert_id']}", None),
            ("PATCH", f"/api/alerts/{alert['alert_id']}", {"status": "resolved"}),
            ("POST", f"/api/alerts/{alert['alert_id']}/ack", None),
            ("PUT", f"/api/alerts/{alert['alert_id']}/worker", {"worker_id": None}),
            ("PUT", f"/api/alerts/{own_alert}/worker", {"worker_id": person}),
            ("GET", f"/api/workers/{person}", None), ("PATCH", f"/api/workers/{person}", {"name": "x"}),
            ("POST", f"/api/workers/{person}/temporary-password", None),
            ("PATCH", f"/api/users/{user}", {"name": "x"}), ("DELETE", f"/api/users/{user}", None),
            ("POST", f"/api/users/{user}/temporary-password", None),
            ("PUT", f"/api/job-roles/{role}", {"title": "x", "ppe": []}),
            ("PUT", f"/api/zones/{zone}", {"camera_id": "cam1", "name": "x", "kind": "restricted", "polygon": polygon}),
            ("POST", "/api/zones", {"camera_id": "cam3", "name": "x", "kind": "restricted", "polygon": polygon}),
            ("GET", f"/api/incidents/{incident}/report.pdf", None),
            ("POST", "/api/demo/scenarios", {"scenario": "missing_vest", "worker_id": person})):
        assert client.request(method, path, headers=delta, json=body).status_code == 404, (method, path)
    pic = next(a["snapshot_url"] for a in client.get("/api/alerts", headers=nile).json() if a["snapshot_url"])
    assert client.get(pic, headers=nile).status_code == 200
    assert client.get(pic, headers=delta).status_code == 404
    assert client.get(pic + "?w=160", headers=delta).status_code == 404


def test_worker_sees_only_own_violations_and_pictures():
    m = h(manager())
    alerts = client.get("/api/alerts?limit=500", headers=m).json()
    a, b = worker("NILE", "1025"), worker("NILE", "1026")
    mine = {v["alert_id"] for v in client.get("/api/me/violations", headers=h(a)).json()}
    assert mine == {x["alert_id"] for x in alerts if x["worker"] and x["worker"]["employee_id"] == "1025"}
    made = client.post("/api/demo/scenarios", headers=m, json={"scenario": "missing_helmet", "worker_id": b["user"]["id"]}).json()
    assert client.get(f"/api/me/violations/{made['alert_id']}", headers=h(b)).status_code == 200
    assert client.get(made["snapshot_url"], headers=h(b)).status_code == 200
    assert client.get(f"/api/me/violations/{made['alert_id']}", headers=h(a)).status_code == 404
    assert client.get(made["snapshot_url"], headers=h(a)).status_code == 404


# ---------------- workers, PPE, alerts, notifications ----------------

def test_profile_job_and_ppe():
    p = client.get("/api/me/profile", headers=h(worker("DELTA", "2001"))).json()
    assert p["job_title"] == "Welding Worker" and p["department"] == "Welding" and p["location"] == "Welding hall"
    assert p["required_ppe"] == ["welding_helmet", "gloves", "protective_clothing"]
    assert {i["status"] for i in p["ppe_status"]} == {"not_checked"}  # the model has no such classes


def test_missing_ppe_shows_until_resolved():
    m, w = h(manager()), worker("NILE", "1029")
    made = client.post("/api/demo/scenarios", headers=m, json={"scenario": "missing_vest", "worker_id": w["user"]["id"]}).json()

    def vest():
        return next(i["status"] for i in client.get("/api/me/profile", headers=h(w)).json()["ppe_status"] if i["item"] == "vest")
    assert made["simulated"] and vest() == "missing"
    for v in client.get("/api/me/violations", headers=h(w)).json():
        client.patch(f"/api/alerts/{v['alert_id']}", headers=m, json={"status": "resolved"})
    assert vest() == "clear"


def test_ppe_is_configurable():
    m = h(manager("delta.manager"))
    role = next(r for r in client.get("/api/company", headers=m).json()["job_roles"] if r["title"] == "Machine Operator")
    r = client.put(f"/api/job-roles/{role['id']}", headers=m, json={"title": role["title"], "ppe": ["helmet", "boots"]})
    assert r.json()["ppe"] == ["helmet", "boots"]
    assert client.get("/api/me/profile", headers=h(worker("DELTA", "2002"))).json()["required_ppe"] == ["helmet", "boots"]
    assert client.put(f"/api/job-roles/{role['id']}", headers=m, json={"title": "x", "ppe": ["cape"]}).status_code == 422


def test_scenario_notifies_manager_and_worker_and_status_syncs():
    m, w = manager(), worker("NILE", "1027")
    with client.websocket_connect("/ws/alerts") as mine, client.websocket_connect("/ws/alerts") as theirs:
        mine.send_json({"token": m["token"]})
        theirs.send_json({"token": w["token"]})
        assert mine.receive_json()["type"] == theirs.receive_json()["type"] == "ready"
        made = client.post("/api/demo/scenarios", headers=h(m), json={"scenario": "danger_zone", "worker_id": w["user"]["id"]}).json()
        assert made["violation"] == "danger_zone" and made["zone"] and made["status"] == "new"
        assert mine.receive_json()["type"] == "violation"
        n = mine.receive_json()
        assert n["type"] == "notification" and n["simulated"] and n["title"] == "Critical safety alert" and "#1027" in n["body"]
        n = theirs.receive_json()
        assert n["type"] == "notification" and n["alert_id"] == made["alert_id"]
        client.patch(f"/api/alerts/{made['alert_id']}", headers=h(m), json={"status": "investigating", "note": "private"})
        assert mine.receive_json()["type"] == "ack"
        assert mine.receive_json()["status"] == "investigating"
    v = client.get(f"/api/me/violations/{made['alert_id']}", headers=h(w)).json()
    assert v["status"] == "investigating" and "private" not in json.dumps(v)
    box = client.get("/api/notifications", headers=h(w)).json()
    item = next(i for i in box["items"] if i["alert_id"] == made["alert_id"])
    assert not item["read"] and item["delivery"] == "in_app"
    assert client.post(f"/api/notifications/{item['id']}/read", headers=h(m)).status_code == 404
    client.post(f"/api/notifications/{item['id']}/read", headers=h(w))
    assert client.get("/api/notifications", headers=h(w)).json()["unread"] == box["unread"] - 1


def test_alert_filters():
    m = h(manager())
    every = client.get("/api/alerts?limit=500", headers=m).json()
    for query, check in (("violation=no_helmet", lambda a: a["violation"] == "no_helmet"),
                         ("status=resolved", lambda a: a["status"] == "resolved"),
                         ("camera=cam2", lambda a: a["camera_id"] == "cam2"),
                         ("department=Electrical", lambda a: a["department"] == "Electrical"),
                         ("location=Yard B", lambda a: a["location"] == "Yard B"),
                         ("source=demo", lambda a: a["simulated"])):
        got = client.get(f"/api/alerts?limit=500&{query}", headers=m).json()
        assert got and all(map(check, got)) and len(got) == len([a for a in every if check(a)]), query
    split = [len(client.get(f"/api/alerts?limit=500&{q}", headers=m).json())
             for q in ("hour_from=6&hour_to=11", "hour_from=12&hour_to=5")]
    assert sum(split) == len(every)


# ---------------- camera pipeline ----------------

def test_ingest_goes_to_the_companys_own_camera():
    body = {"event_id": "ev-1", "camera_id": "cam1", "track_id": 7, "violation": "no_helmet", "ts": NOW, "confidence": 0.9,
            "bbox": [1, 2, 30, 40], "snapshot_jpeg_base64": base64.b64encode(jpeg()).decode()}
    nile, delta = key_for("NILE"), key_for("DELTA")
    assert client.post("/api/ingest/events", json=body).status_code == 401
    assert client.post("/api/ingest/events", json=body, headers={"X-API-Key": "wrong"}).status_code == 401
    made = client.post("/api/ingest/events", json=body, headers=nile).json()
    assert client.post("/api/ingest/events", json=body, headers=nile).json() == made  # sent twice, stored once
    assert client.post("/api/ingest/events", json=body, headers=delta).status_code == 409
    for state in ("update", "end"):
        assert client.post("/api/ingest/events", json=dict(body, state=state), headers=delta).status_code == 404
    a = client.get(f"/api/alerts/{made['alert_id']}", headers=h(manager())).json()
    assert a["source"] == "ai" and not a["simulated"] and a["worker"] is None
    assert client.get(f"/api/alerts/{made['alert_id']}", headers=h(manager("delta.manager"))).status_code == 404
    r = client.post("/api/ingest/events", json=dict(body, state="update", violation="no_helmet_no_vest"), headers=nile)
    assert r.status_code == 201 and client.get(f"/api/alerts/{made['alert_id']}", headers=h(manager())).json()["violation"] == "no_helmet_no_vest"
    # the manager says who it is: only then does the worker hear about it
    w = worker("NILE", "1028")
    before = client.get("/api/notifications", headers=h(w)).json()["unread"]
    client.put(f"/api/alerts/{made['alert_id']}/worker", headers=h(manager()), json={"worker_id": w["user"]["id"]})
    assert client.get("/api/notifications", headers=h(w)).json()["unread"] == before + 1
    assert client.post("/api/ingest/events", json=dict(body, state="end"), headers=nile).status_code == 201


def test_old_single_company_key_still_works():
    r = client.post("/api/ingest/tracks", headers={"X-API-Key": "legacy-key-for-tests"},
                    json={"camera_id": "1", "ts": NOW, "track_ids": [1, 2]})
    assert r.json()["new_tracks"] == 2


@pytest.mark.parametrize("event_id", ["../../evil", "a/b", "..\\evil", "x" * 65, ""])
def test_event_id_cannot_be_a_path(event_id):
    r = client.post("/api/ingest/events", headers=key_for("NILE"),
                    json={"event_id": event_id, "camera_id": "cam1", "violation": "no_vest", "ts": NOW})
    assert r.status_code == 422


def test_zone_entry_from_real_tracking():
    k, m = key_for("NILE"), h(manager())
    client.post("/api/ingest/frame?camera_id=cam1", headers=k, content=jpeg())

    def send(bbox):
        return client.post("/api/ingest/tracks", headers=k, json={
            "camera_id": "cam1", "ts": NOW, "track_ids": [50], "frame_size": [1000, 1000],
            "people": [{"track_id": 50, "bbox": bbox}]}).json()["zone_alerts"]
    assert send([100, 100, 200, 900]) == 0   # stands outside
    assert send([700, 100, 800, 900]) == 1   # walks in
    assert send([710, 100, 810, 900]) == 0   # still inside: no second alert
    assert send([100, 100, 200, 900]) == 0   # out again
    a = next(a for a in client.get("/api/alerts?violation=restricted_zone&source=ai", headers=m).json())
    assert a["zone"] == "Excavation edge" and a["end_ts"] and client.get(a["snapshot_url"], headers=m).status_code == 200


def test_live_video_stays_in_the_company():
    client.post("/api/ingest/frame?camera_id=cam1", headers=key_for("NILE"), content=jpeg())
    assert client.get("/api/live/cameras", headers=h(manager())).json() == {"cameras": ["cam1"]}
    assert client.get("/api/live/cameras", headers=h(manager("delta.manager"))).json() == {"cameras": []}
    with client.websocket_connect("/ws/live") as ws:
        ws.send_json({"token": manager()["token"], "camera": "cam1"})
        assert ws.receive_json() == {"type": "ready", "camera": "cam1"}
        assert ws.receive_bytes() == jpeg()
    for token, code in ((worker()["token"], 4403), ("nonsense", 4401)):
        with client.websocket_connect("/ws/live") as ws:
            ws.send_json({"token": token, "camera": "cam1"})
            with pytest.raises(WebSocketDisconnect) as e:
                ws.receive_json()
            assert e.value.code == code


def test_signing_out_closes_the_live_connection(monkeypatch):
    monkeypatch.setattr(main, "SESSION_CHECK_SECONDS", 0.05)
    s = manager()
    with client.websocket_connect("/ws/alerts") as ws:
        ws.send_json({"token": s["token"]})
        ws.receive_json()
        client.post("/api/auth/logout", headers=h(s))
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
        assert e.value.code == 4401


# ---------------- accounts and passwords ----------------

def test_new_worker_must_choose_a_password():
    m = h(manager())
    c = client.get("/api/company", headers=m).json()
    body = {"employee_id": "3001", "name": "New Person", "department_id": c["departments"][0]["id"], "job_role_id": c["job_roles"][0]["id"]}
    made = client.post("/api/workers", headers=m, json=body).json()
    assert client.post("/api/workers", headers=m, json=body).status_code == 409
    s = client.post("/api/auth/worker/login", json={"company": "nile", "employee_id": "3001", "password": made["temporary_password"]}).json()
    assert s["user"]["must_change_password"]
    assert client.get("/api/me/profile", headers=h(s)).status_code == 403
    for bad in ("short1", "onlyletters", "New Person"):
        assert client.post("/api/auth/change-password", headers=h(s), json={
            "current_password": made["temporary_password"], "new_password": bad}).status_code == 422
    assert client.post("/api/auth/change-password", headers=h(s), json={
        "current_password": made["temporary_password"], "new_password": "bricks and 7 cranes"}).status_code == 200
    assert client.get("/api/me/profile", headers=h(s)).status_code == 200
    client.patch(f"/api/workers/{made['worker']['id']}", headers=m, json={"disabled": True})
    assert client.get("/api/me/profile", headers=h(s)).status_code == 401


def test_user_management_and_reset(capsys):
    m = h(manager())
    made = client.post("/api/users", headers=m, json={"name": "New HSE", "email": "new@nile.test", "role": "hse"}).json()
    uid = made["user"]["id"]
    assert client.post("/api/users", headers=m, json={"name": "a", "email": "bad", "role": "hse"}).status_code == 422
    assert client.post("/api/users", headers=m, json={"name": "a", "email": "new@nile.test", "role": "hse"}).status_code == 409
    assert client.post("/api/auth/forgot-password", json={"email": "nobody@nile.test"}).json() == {"ok": True}
    client.post("/api/auth/forgot-password", json={"email": "new@nile.test"})
    token = capsys.readouterr().out.split("token=")[1].split()[0]
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "cranes and 9 bricks"}).status_code == 200
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "cranes and 8 bricks"}).status_code == 400
    s = client.post("/api/auth/login", json={"email": "new@nile.test", "password": "cranes and 9 bricks"}).json()
    client.patch(f"/api/users/{uid}", headers=m, json={"disabled": True})
    assert client.get("/api/alerts", headers=h(s)).status_code == 401
    assert client.delete(f"/api/users/{uid}", headers=m).status_code == 200
    me = next(u["id"] for u in client.get("/api/users", headers=m).json() if u["is_me"])
    assert client.delete(f"/api/users/{me}", headers=m).status_code == 400


# ---------------- existing dashboard features ----------------

def test_statistics_reports_and_pages():
    m = h(manager())
    s = client.get("/api/statistics", headers=m).json()
    assert s["violations"] > 0 and 0 <= s["safety_index"] <= 1 and s["persons_seen"] > 0
    a = client.get("/api/analytics?days=14", headers=m).json()
    assert len(a["days"]) == 14 and sum(a["violationsByDay"]) >= sum(a["violationsByHour"])
    incident = client.get("/api/incidents", headers=m).json()[0]
    for lang in ("ar", "en"):
        assert client.get(f"/api/incidents/{incident['id']}/report.pdf?lang={lang}", headers=m).content.startswith(b"%PDF")
    for page in ("/", "/dashboard", "/dashboard/alerts", "/forgot-password", "/reset-password", "/api.js"):
        assert client.get(page).status_code == 200, page
    assert client.get("/reset-password.html?token=x", follow_redirects=False).headers["location"] == "/reset-password?token=x"


def test_protection_headers_and_limits():
    r = client.get("/api/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers
    assert r.headers["X-Frame-Options"] == "DENY" and "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    r = client.post("/api/auth/login", content=b"x" * (main.MAX_BODY + 1), headers={"Content-Type": "application/json"})
    assert r.status_code == 413
    assert client.get("/api/snapshots/../t.db", headers=h(manager())).status_code == 404
    assert "stream_url" not in client.get("/api/cameras", headers=h(manager())).text
