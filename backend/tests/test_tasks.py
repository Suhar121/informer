import pytest

DAILY = {"title": "Gym", "instruction": "Push me", "repeat": "daily", "time": "18:00"}


def test_create_daily(client):
    r = client.post("/api/tasks", json=DAILY)
    assert r.status_code == 201, r.text
    tasks = client.get("/api/tasks").json()
    assert [t["title"] for t in tasks] == ["Gym"]


@pytest.mark.parametrize(
    "patch",
    [
        {"time": "25:00"},
        {"repeat": "weekly", "days": ""},
        {"repeat": "once", "date": "2020-01-01", "time": "08:00"},
        {"repeat": "once"},
    ],
)
def test_invalid_schedules(client, patch):
    r = client.post("/api/tasks", json={**DAILY, **patch})
    assert r.status_code == 422, r.text


def test_update_and_delete(client):
    tid = client.post("/api/tasks", json=DAILY).json()["id"]
    r = client.put(f"/api/tasks/{tid}", json={**DAILY, "title": "Run"})
    assert r.json()["title"] == "Run"
    assert client.delete(f"/api/tasks/{tid}").status_code == 204
    assert client.put(f"/api/tasks/{tid}", json=DAILY).status_code == 404
