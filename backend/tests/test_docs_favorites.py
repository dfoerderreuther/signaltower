import unittest

from tests import test_project_readme as base


class DocsFavoritesTests(unittest.TestCase):
    setUp = base.ProjectReadmeTests.setUp
    create_project = base.ProjectReadmeTests.create_project

    def favorites(self):
        r = self.client.get(f"{self.url}/docs/favorites")
        self.assertEqual(r.status_code, 200)
        return r.json()["favorites"]

    def test_favorite_toggle_move_and_delete(self):
        self.create_project()
        (self.folder / "specs").mkdir()
        (self.folder / "specs" / "plan.md").write_text("# Plan\n")
        (self.folder / "main.py").write_text("")
        self.assertEqual(self.favorites(), ["README.md"])  # default

        self.client.post(f"{self.url}/docs/favorites", json={"path": "README.md", "favorite": False})
        self.assertEqual(self.favorites(), [])  # stays off once removed
        r = self.client.post(f"{self.url}/docs/favorites", json={"path": "specs/plan.md"})
        self.assertEqual(r.json()["favorites"], ["specs/plan.md"])
        self.client.post(f"{self.url}/docs/favorites", json={"path": "README.md"})
        self.assertEqual(self.favorites(), ["specs/plan.md", "README.md"])

        self.assertEqual(self.client.post(f"{self.url}/docs/favorites", json={"path": "main.py"}).status_code, 400)

        self.client.post(f"{self.url}/files/move", json={"src": "specs", "dst": "docs"})
        self.assertEqual(self.favorites(), ["docs/plan.md", "README.md"])

        self.client.post(f"{self.url}/docs/favorites", json={"path": "README.md", "favorite": False})
        self.assertEqual(self.favorites(), ["docs/plan.md"])

        self.assertEqual(self.client.delete(f"{self.url}/files", params={"path": "docs/plan.md"}).status_code, 204)
        self.assertEqual(self.favorites(), [])


class UploadTests(unittest.TestCase):
    setUp = base.ProjectReadmeTests.setUp
    create_project = base.ProjectReadmeTests.create_project

    def test_upload_into_folder_conflict_and_overwrite(self):
        self.create_project()
        url = f"{self.url}/upload"
        r = self.client.put(url, params={"path": "in/data/a.bin"}, content=b"\x00\x01abc")
        self.assertEqual(r.status_code, 201)
        self.assertEqual((self.folder / "in" / "data" / "a.bin").read_bytes(), b"\x00\x01abc")
        self.assertEqual(self.client.put(url, params={"path": "in/data/a.bin"}, content=b"x").status_code, 409)
        r = self.client.put(url, params={"path": "in/data/a.bin", "overwrite": "true"}, content=b"new")
        self.assertEqual(r.status_code, 201)
        self.assertEqual((self.folder / "in" / "data" / "a.bin").read_bytes(), b"new")
        self.assertEqual(self.client.put(url, params={"path": "../x"}, content=b"x").status_code, 400)
        self.assertEqual(self.client.put(url, params={"path": "in"}, content=b"x").status_code, 400)
        self.assertEqual([p.name for p in (self.folder / "in" / "data").iterdir()], ["a.bin"])
