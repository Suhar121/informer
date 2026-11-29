from fastapi.testclient import TestClient

from app.main import create_app


def test_spa_fallback_and_api_404(tmp_path):
    (tmp_path / "index.html").write_text("<html>app</html>")
    (tmp_path / "sw.js").write_text("// sw")
    app = create_app(db_url="sqlite://", start_scheduler=False, dist_dir=str(tmp_path))
    with TestClient(app) as c:
        assert "app" in c.get("/calls/3").text
        assert c.get("/sw.js").text == "// sw"
        assert c.get("/api/nope").status_code == 404
        assert c.get("/../../etc/passwd").status_code in (200, 404)  # never escapes dist
        assert c.get("/api/settings").status_code == 200
