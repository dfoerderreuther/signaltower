import unittest

from tests.test_repositories import RepositoryTests


class GitSyncTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = RepositoryTests.asyncSetUp
    git = RepositoryTests.git
    init = RepositoryTests.init
    commit = RepositoryTests.commit

    async def clones(self):
        """The project as a clone of a bare remote, plus a second clone of it."""
        remote, other = self.temp / "remote.git", self.temp / "other"
        await self.git(self.temp, "init", "-q", "--bare", str(remote))
        await self.init(self.root)
        (self.root / "a.txt").write_text("one\n")
        await self.commit(self.root)
        await self.git(self.root, "remote", "add", "origin", str(remote))
        await self.git(self.root, "push", "-q", "-u", "origin", "HEAD")
        await self.git(self.temp, "clone", "-q", str(remote), str(other))
        await self.init(other)
        return other

    def sync(self, *paths):
        return self.client.post(self.url + "/git/sync", json={"paths": list(paths)})

    async def test_commits_pulls_and_pushes(self):
        other = await self.clones()
        (other / "b.txt").write_text("theirs\n")
        await self.commit(other)
        await self.git(other, "push", "-q")
        (self.root / "c.txt").write_text("mine\n")
        response = self.sync("c.txt")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["conflicts"], [])
        self.assertEqual((response.json()["status"]["ahead"], response.json()["status"]["behind"]), (0, 0))
        self.assertTrue((self.root / "b.txt").exists())
        await self.git(other, "pull", "-q")
        self.assertTrue((other / "c.txt").exists())

    async def test_conflict_is_resolved_in_the_file_and_synced_again(self):
        other = await self.clones()
        (other / "a.txt").write_text("theirs\n")
        await self.commit(other)
        await self.git(other, "push", "-q")
        (self.root / "a.txt").write_text("mine\n")
        response = self.sync("a.txt")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["conflicts"], ["a.txt"])
        self.assertEqual(self.sync("a.txt").status_code, 409)  # markers still there
        (self.root / "a.txt").write_text("both\n")
        response = self.sync("a.txt")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["conflicts"], [])
        await self.git(other, "pull", "-q")
        self.assertEqual((other / "a.txt").read_text(), "both\n")

    async def test_without_a_remote_only_commits(self):
        await self.init(self.root)
        (self.root / "a.txt").write_text("one\n")
        response = self.sync("a.txt")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["conflicts"], [])
        self.assertFalse(response.json()["status"]["remote"])
        self.assertNotIn("a.txt", [c["path"] for c in response.json()["status"]["changes"]])
