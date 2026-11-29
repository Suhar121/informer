def test_get_masks_key(client):
    r = client.put("/api/settings", json={"api_key": "sk-abcdef1234"})
    assert r.status_code == 200
    r = client.get("/api/settings")
    assert r.json()["api_key"] == "••••1234"
    assert r.json()["agent_name"] == "Nova"


def test_empty_or_masked_key_keeps_existing(client, session):
    from app.settings_repo import get_settings

    client.put("/api/settings", json={"api_key": "sk-abcdef1234"})
    client.put("/api/settings", json={"api_key": ""})
    client.put("/api/settings", json={"api_key": "••••1234", "model": "x"})
    session.expire_all()
    s = get_settings(session)
    assert s.api_key == "sk-abcdef1234"
    assert s.model == "x"
