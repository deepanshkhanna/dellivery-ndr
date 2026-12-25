from reviewer import create_review_app


def test_public_reviewer_isolated_from_private_ops_and_other_visitors(tmp_path):
    app = create_review_app(
        {
            "TESTING": True,
            "DATABASE_PATH": tmp_path / "private.sqlite3",
            "OPS_TOKEN": "private-key",
            "ENABLE_EVAL_HOOKS": False,
        }
    )
    a, b = app.test_client(), app.test_client()
    assert a.get("/").location == "/demo/"
    assert a.get("/demo/").status_code == 200
    assert b.get("/demo/").status_code == 200
    assert a.get("/ops/").status_code == 200
    assert a.get("/api/ops/cases").status_code == 401
    assert (
        a.get("/api/ops/cases", headers={"Authorization": "Bearer private-key"}).json["total"] == 0
    )
    assert a.post("/demo/api/eval/conversations", json={}).status_code == 404
    assert a.post("/api/eval/conversations", json={}).status_code == 404
    cases = a.get("/demo/api/ops/cases").json["cases"]
    assert len(cases) == 7
    slot = next(c for c in cases if c["awb"] == "DEMO-SLOT")
    chat = a.get("/demo/api/ops/cases/" + slot["id"]).json["customer_url"]
    assert a.get("/demo" + chat).status_code == 200
    assert b.get("/demo" + chat).status_code == 404
    assert a.get(chat).status_code == 404
    token = chat.rsplit("/", 1)[1]
    from scripts.local_demo import ist_date, slot_message

    assert (
        a.post(
            "/demo/api/customer/" + token + "/messages", json={"text": slot_message(ist_date())}
        ).status_code
        == 200
    )
    assert (
        a.post("/demo/api/customer/" + token + "/messages", json={"text": "Yes"}).status_code == 200
    )
    assert a.get("/demo/api/ops/cases/" + slot["id"]).json["status"] == "resolved"
    assert b.get("/demo/api/ops/cases/" + slot["id"]).status_code == 404
    assert (
        a.get("/api/ops/cases", headers={"Authorization": "Bearer private-key"}).json["total"] == 0
    )


def test_limits_and_host_origin_boundary(tmp_path, monkeypatch):
    import reviewer

    monkeypatch.setattr(reviewer, "MAX_SESSIONS", 1)
    monkeypatch.setattr(reviewer, "MAX_WRITES", 1)
    app = create_review_app(
        {
            "TESTING": True,
            "DATABASE_PATH": tmp_path / "private.sqlite3",
            "OPS_TOKEN": "private-key",
            "ENABLE_EVAL_HOOKS": True,
            "TRUSTED_HOSTS": ["localhost"],
        }
    )
    a, b = app.test_client(), app.test_client()
    assert a.get("/", base_url="https://attacker.invalid").status_code == 400
    assert a.get("/demo/", base_url="https://attacker.invalid").status_code == 400
    assert a.get("/demo/").status_code == 200
    assert b.get("/demo/").status_code == 503
    assert (
        a.post(
            "/demo/api/ops/sync", headers={"Origin": "https://attacker.invalid"}, json={}
        ).status_code
        == 403
    )
    assert a.post("/demo/api/eval/conversations", json={}).status_code == 404
    assert a.post("/api/eval/conversations", json={}).status_code == 400
    assert a.get("/demo/../api/ops/cases").status_code == 404
    assert (
        a.get("/demo/api/ops/cases", headers={"Authorization": "Bearer private-key"}).json["total"]
        == 7
    )
    assert a.post("/demo/api/ops/sync", json={}).status_code == 202
    assert a.post("/demo/api/ops/sync", json={}).status_code == 429
    for session in app.wsgi_app.sessions.values():
        session.expires = 0
    assert a.get("/demo/api/ops/cases").status_code == 403
    assert b.get("/demo/").status_code == 200
