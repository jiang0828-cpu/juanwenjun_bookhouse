"""Tests for 书屋管理 curation: ordering, featured, listing, badges, public build and auto-writer filtering."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bookhouse_cli as cli  # noqa: E402
import cloud_auto_write as cw  # noqa: E402

REPO = Path(__file__).resolve().parent.parent


def works(*ids):
    return [{"id": i, "title": i} for i in ids]


class ApplyCurationTest(unittest.TestCase):
    def test_empty_curation_keeps_order_and_features_first(self) -> None:
        out = cli.apply_curation(works("A", "B", "C"), {"featured": "", "order": [], "works": {}})
        self.assertEqual([w["id"] for w in out], ["A", "B", "C"])
        self.assertTrue(out[0]["featured"])
        self.assertTrue(all(w["listed"] and w["auto_write"] for w in out))

    def test_order_featured_badge(self) -> None:
        cur = {"featured": "C", "order": ["C", "A"], "works": {"A": {"badge": "新书"}, "B": {"badge": "乱填"}}}
        out = cli.apply_curation(works("A", "B", "C"), cur)
        self.assertEqual([w["id"] for w in out], ["C", "A", "B"])  # unnamed B goes last
        self.assertTrue(next(w for w in out if w["id"] == "C")["featured"])
        self.assertEqual(next(w for w in out if w["id"] == "A")["badge"], "新书")
        self.assertEqual(next(w for w in out if w["id"] == "B")["badge"], "")  # invalid badge dropped

    def test_unlisted_featured_falls_back(self) -> None:
        cur = {"featured": "A", "order": [], "works": {"A": {"listed": False}}}
        out = cli.apply_curation(works("A", "B"), cur)
        self.assertFalse(out[0]["listed"])
        self.assertEqual([w["id"] for w in out if w["featured"]], ["B"])

    def test_multiple_featured_capped_at_three_in_display_order(self) -> None:
        cur = {"featured": ["D", "B", "A", "C"], "order": ["A", "B", "C", "D"], "works": {}}
        out = cli.apply_curation(works("A", "B", "C", "D"), cur)
        feat = sorted((w for w in out if w["featured"]), key=lambda w: w["featured_rank"])
        self.assertEqual([w["id"] for w in feat], ["A", "B", "C"])  # 最多 3 部，按陈列顺序
        self.assertEqual([w["featured_rank"] for w in feat], [1, 2, 3])
        self.assertFalse(next(w for w in out if w["id"] == "D")["featured"])

    def test_two_featured_skip_unlisted(self) -> None:
        cur = {"featured": ["A", "B", "C"], "order": [], "works": {"B": {"listed": False}}}
        out = cli.apply_curation(works("A", "B", "C"), cur)
        self.assertEqual([w["id"] for w in out if w["featured"]], ["A", "C"])

    def test_bad_file_gives_empty_curation(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "c.json").write_text("{not json", encoding="utf-8")
            self.assertEqual(cli.load_curation(tmp / "c.json"), {"featured": [], "order": [], "works": {}, "shelves": []})
            self.assertEqual(cli.load_curation(tmp / "missing.json")["works"], {})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_genre_collection_override(self) -> None:
        ws = [{"id": "A", "genre": "社会学", "collection": "田野切片"}, {"id": "B", "genre": "散文随笔", "collection": "灯下随笔"}]
        cur = {"works": {"A": {"genre": "科普", "collection": "生活科学"}, "B": {"genre": "  ", "collection": ""}}}
        out = {w["id"]: w for w in cli.apply_curation(ws, cur)}
        self.assertEqual((out["A"]["genre"], out["A"]["collection"]), ("科普", "生活科学"))
        self.assertEqual((out["B"]["genre"], out["B"]["collection"]), ("散文随笔", ""))  # blank genre ignored

    def test_shelves_cleaned(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "c.json").write_text(json.dumps({"shelves": [
                {"name": " 科普 ", "collections": ["生活科学", "", 3]}, {"name": ""}, "bad"]}, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(cli.load_curation(tmp / "c.json")["shelves"], [{"name": "科普", "collections": ["生活科学"]}])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_bom_file_accepted(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "c.json").write_text('{"featured": "A"}', encoding="utf-8-sig")
            self.assertEqual(cli.load_curation(tmp / "c.json")["featured"], ["A"])  # 旧版字符串转为列表
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_repo_curation_valid(self) -> None:
        cur = cli.load_curation(REPO / "curation.json")
        self.assertGreaterEqual(len(cur["shelves"]), 1)
        names = {s["name"] for s in cur["shelves"]}
        for w in cli.load_all_data()["works"]:
            if w.get("listed", True):  # 上架作品的分类必须已登记，下架作品不复活已删除的分类
                self.assertIn(w["genre"], names, w["id"])
        self.assertTrue(cur["featured"])

    def test_public_data_drops_unlisted_and_logs(self) -> None:
        data = {"masters": [], "works": [{"id": "A", "listed": True}, {"id": "B", "listed": False}],
                "write_log": [{"x": 1}], "curation": {"featured": "A"}}
        out = cli.public_data(data)
        self.assertEqual([w["id"] for w in out["works"]], ["A"])
        self.assertEqual(out["write_log"], [])
        self.assertEqual(out["curation"], {})


class AutoWriterRespectsCurationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        shutil.copytree(REPO / "works", self.tmp / "works")
        self.p = mock.patch.object(cw, "ROOT", self.tmp)
        self.p.start()

    def tearDown(self) -> None:
        self.p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def names(self) -> set:
        return {w["meta"]["id"] for w in cw.load_works()}

    def test_unlisted_and_paused_skipped(self) -> None:
        before = self.names()
        (self.tmp / "curation.json").write_text(json.dumps({"works": {
            "W-002": {"listed": False}, "W-003": {"auto_write": False}, "W-004": {"listed": True},
            "W-008": {"deleted": True, "listed": True, "auto_write": True}}}), encoding="utf-8")
        after = self.names()
        self.assertEqual(before - after, {"W-002", "W-003", "W-008"})

    def test_no_curation_file_writes_all(self) -> None:
        self.assertGreaterEqual(len(self.names()), 8)


class TemplateTest(unittest.TestCase):
    def test_manage_tab_between_masters_and_docs(self) -> None:
        html = (REPO / "public" / "index.html").read_text(encoding="utf-8")
        i_m, i_g, i_d = html.index('data-view="masters"'), html.index('data-view="manage"'), html.index('data-view="docs"')
        self.assertTrue(i_m < i_g < i_d)
        self.assertIn('id="view-manage"', html)

    def test_direct_shelf_confirm_without_github_redirect(self) -> None:
        html = (REPO / "public" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("edit/main/curation.json", html)
        self.assertNotIn("window.prompt(", html)
        self.assertNotIn("window.confirm(", html)
        self.assertNotIn("promptAdminReauthForSave", html)
        self.assertIn('data-mg="work-unlist"', html)
        self.assertIn('data-mg="work-del"', html)
        self.assertIn('data-mg="work-restore"', html)
        self.assertIn('data-mg="inline-ok"', html)
        self.assertIn('data-mg="inline-cancel"', html)
        self.assertIn("X-Admin-Digest", html)
        self.assertIn("确认保存（立即生效）", html)
        self.assertIn("async function saveCurationOnline(", html)
        self.assertIn("async function syncRemoteCuration()", html)
        self.assertIn('fetch("/api/curation"', html)


class DirectCurationApiTest(unittest.TestCase):
    def setUp(self) -> None:
        sys.path.insert(0, str(REPO / "deploy"))
        import feedback_server as fs
        import feedback_evolve as fe
        from http.server import ThreadingHTTPServer
        import threading

        self.fs = fs
        self.fe = fe
        self.tmp = Path(tempfile.mkdtemp())
        self.db_path = self.tmp / "fb.db"
        self.conn = fs.init_db(self.db_path)
        self.user_hash = fs.sha256_hex("super")
        self.pass_hash = fs.sha256_hex("test-admin-pass-2026")
        handler = fs.make_handler(
            self.conn,
            admin_token="ci-token",
            admin_user_hash=self.user_hash,
            admin_pass_hash=self.pass_hash,
            github_sync_token="",
        )
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = self.srv.server_address[1]
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()
        self.conn.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def api(self, path: str, method: str = "GET", body: dict | None = None, token: str = "", extra_headers: dict | None = None) -> tuple[int, dict]:
        import urllib.error
        import urllib.request

        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json", **(extra_headers or {})}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, method=method, headers=headers)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def test_admin_login_and_direct_curation_save_and_remote_pull(self) -> None:
        # Initial curation is empty/None
        st0, r0 = self.api("/api/curation")
        self.assertEqual(st0, 200)
        self.assertIsNone(r0["curation"])

        # Wrong password rejected
        st_bad, _ = self.api("/api/admin/login", "POST", {"username": "super", "password": "wrong"})
        self.assertEqual(st_bad, 401)

        # Unauthenticated save rejected
        st_unauth, _ = self.api("/api/curation", "POST", {"curation": {"order": ["W-001"]}})
        self.assertEqual(st_unauth, 401)

        # Valid admin login returns signed bearer token
        st_ok, login_res = self.api("/api/admin/login", "POST", {"username": "super", "password": "test-admin-pass-2026"})
        self.assertEqual(st_ok, 200)
        tok = login_res["token"]
        self.assertTrue(tok.startswith("wj1."))

        # Direct save sanitizes reserved words, invalid badges, and caps featured at 3
        payload = {
            "featured": ["W-012", "W-011", "W-001", "W-008"],
            "order": ["W-012", "W-011", "W-001"],
            "shelves": [
                {"name": "心性哲思", "collections": ["佛学与觉察", "古典哲思", "全部合集"]},
                {"name": "全部", "collections": ["非法保留字"]},
                {"name": "科普新知", "collections": ["博物"], "color": "#2E6F6D"},
            ],
            "works": {
                "W-012": {"listed": True, "auto_write": True, "badge": "新书", "genre": "心性哲思", "collection": "古典哲思"},
                "W-011": {"listed": True, "auto_write": False, "badge": "非法角标", "genre": "心性哲思", "collection": "佛学与觉察"},
                "W-001": {"listed": False, "auto_write": False, "badge": "推荐"},
            },
        }
        st_save, save_res = self.api("/api/curation", "POST", {"curation": payload}, token=tok)
        self.assertEqual(st_save, 200)
        saved = save_res["curation"]
        self.assertEqual(saved["featured"], ["W-012", "W-011", "W-001"])
        self.assertEqual([s["name"] for s in saved["shelves"]], ["心性哲思", "科普新知"])
        self.assertEqual(saved["shelves"][0]["collections"], ["佛学与觉察", "古典哲思"])
        self.assertEqual(saved["works"]["W-011"]["badge"], "")
        self.assertFalse(saved["works"]["W-001"]["listed"])
        self.assertRegex(saved["updated_at"], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")

        # Public GET immediately returns saved curation
        st_get, get_res = self.api("/api/curation")
        self.assertEqual(st_get, 200)
        self.assertEqual(get_res["curation"], saved)

        # Zero-password X-Admin-Digest save works directly & enforces deleted -> listed=False, auto_write=False
        st_digest, dig_res = self.api(
            "/api/curation",
            "POST",
            {"curation": {**saved, "featured": ["W-012", "W-010"], "works": {**saved["works"], "W-010": {"deleted": True, "listed": True, "auto_write": True}}}},
            extra_headers={"X-Admin-Digest": f"{self.user_hash}:{self.pass_hash}"},
        )
        self.assertEqual(st_digest, 200)
        self.assertTrue(dig_res["curation"]["works"]["W-010"]["deleted"])
        self.assertFalse(dig_res["curation"]["works"]["W-010"]["listed"])
        self.assertFalse(dig_res["curation"]["works"]["W-010"]["auto_write"])
        self.assertNotIn("W-010", dig_res["curation"]["featured"])

        # CI feedback_evolve pulls newer remote curation into repo curation.json, and skips when already up-to-date
        repo_dir = self.tmp / "repo"
        repo_dir.mkdir()
        (repo_dir / "curation.json").write_text(json.dumps({"updated_at": "2026-12-11 11:04", "order": []}), encoding="utf-8")
        with mock.patch("urllib.request.urlopen", side_effect=lambda req, timeout=15: urllib_no_proxy(req, timeout)):
            pulled = self.fe.sync_remote_curation(repo_dir, f"http://127.0.0.1:{self.port}/api/feedback")
            self.assertTrue(pulled)
            pulled_again = self.fe.sync_remote_curation(repo_dir, f"http://127.0.0.1:{self.port}")
            self.assertFalse(pulled_again)
        synced_disk = json.loads((repo_dir / "curation.json").read_text(encoding="utf-8"))
        self.assertEqual(synced_disk["shelves"][1]["name"], "科普新知")


def urllib_no_proxy(req, timeout=15):
    import urllib.request
    return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout)


if __name__ == "__main__":
    unittest.main()
