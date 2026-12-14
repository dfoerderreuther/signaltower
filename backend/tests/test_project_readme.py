import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import auth, db, files, store


class ProjectReadmeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.folder = self.root / "project"
        self.folder.mkdir()
        self.user = {"id": "test", "role": "user"}
        for obj, name, value in (
            (db, "DB_PATH", self.root / "test.db"),
            (store, "_projects", {}),
            (store, "_listeners", []),
            (auth, "_lookup", AsyncMock(side_effect=lambda _: self.user)),
        ):
            p = patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        db.init()
        app = FastAPI()
        app.include_router(files.router)
        self.client = self.enterContext(TestClient(app))

    def create_project(self, data=None):
        self.project = store.create_project(str(self.folder), data or {"name": "Project title"})
        self.url = f"/api/projects/{self.project['id']}"
        return self.folder / "README.md"

    def test_creation_initializes_title_and_preserves_existing_content(self):
        readme = self.create_project()
        self.assertEqual(readme.read_text(), "# Project title\n")
        for text in ("# Existing documentation\n\nKeep this.\n", ""):
            with self.subTest(text=text):
                readme.write_text(text)
                store.unregister_project(self.project["id"])
                self.create_project()
                self.assertEqual(readme.read_text(), text)

    def test_creation_uses_adopted_project_title(self):
        self.create_project()
        store.update_project(self.project["id"], {"name": "Saved title"})
        store.unregister_project(self.project["id"])
        (self.folder / "README.md").unlink()
        readme = self.create_project({"name": "Other title"})
        self.assertEqual(readme.read_text(), "# Saved title\n")

    def test_open_creates_missing_readme_and_supports_normal_file_editing(self):
        readme = self.create_project()
        readme.unlink()
        store.update_project(self.project["id"], {"name": "Current title"})
        response = self.client.post(self.url + "/readme")
        self.assertEqual(response.status_code, 200, response.text)
        file = response.json()
        self.assertEqual(file["path"], "README.md")
        self.assertEqual(file["text"], "# Current title\n")
        self.assertEqual(readme.read_text(), file["text"])
        text = "# Current title\n\nProject documentation.\n"
        response = self.client.put(
            self.url + "/file", json={"path": file["path"], "text": text, "mtime": file["mtime"]},
        )
        self.assertEqual(response.status_code, 200, response.text)
        for existing in (text, ""):
            with self.subTest(existing=existing):
                readme.write_text(existing)
                before = readme.stat().st_mtime_ns
                response = self.client.post(self.url + "/readme")
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["text"], existing)
                self.assertEqual(readme.stat().st_mtime_ns, before)

    def test_open_rejects_outside_symlink_and_non_file(self):
        readme = self.create_project()
        readme.unlink()
        outside = self.root / "outside.md"
        readme.symlink_to(outside)
        response = self.client.post(self.url + "/readme")
        self.assertEqual(response.status_code, 400, response.text)
        self.assertFalse(outside.exists())
        readme.unlink()
        readme.mkdir()
        response = self.client.post(self.url + "/readme")
        self.assertEqual(response.status_code, 400, response.text)

    def test_open_requires_project_and_authorized_user(self):
        readme = self.create_project()
        readme.unlink()
        response = self.client.post("/api/projects/missing/readme")
        self.assertEqual(response.status_code, 404, response.text)
        self.user = {"id": "test", "role": "collaborator"}
        response = self.client.post(self.url + "/readme")
        self.assertEqual(response.status_code, 403, response.text)
        self.user = None
        response = self.client.post(self.url + "/readme")
        self.assertEqual(response.status_code, 401, response.text)
        self.assertFalse(readme.exists())
