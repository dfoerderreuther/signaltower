import asyncio
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from app import assistant, main, store, webapp
from tests import test_mcp_lifecycle as base

GIT = {f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER")
       for what, value in (("NAME", "Test"), ("EMAIL", "test@example.com"))}


class WebAppTemplateTests(unittest.IsolatedAsyncioTestCase):
    """The Web App template; the assistant run that creates the apps is faked."""

    tool = base.McpLifecycleTests.tool

    def setUp(self):
        self.client_type = httpx.AsyncClient  # before the fixture patches it for the MCP server
        base.McpLifecycleTests.setUp(self)
        self.sent = []

        async def send(user_id, project_id, text, **kwargs):
            self.sent.append((user_id, text, kwargs))
            code = Path(store.get_project(project_id)["folder"]) / "project"
            for app in webapp.APPS:
                (code / app / "package.json").write_text("{}")
            return "sent"

        for p in (patch.object(assistant, "send", send), patch.dict(os.environ, GIT),
                  patch.dict(webapp.repositories.ENV, GIT),
                  patch.object(webapp, "START_WAIT", 0)):  # no servers are started here
            p.start()
            self.addCleanup(p.stop)

    async def client_get(self, path):
        transport = httpx.ASGITransport(app=main.app)
        async with self.client_type(transport=transport, base_url="http://test") as client:
            return (await client.get(path)).json()

    def items(self, project_id):
        return {n["name"]: n for n in [*store.list_agents(), *store.list_triggers()] if n["project_id"] == project_id}

    async def test_template_sets_up_board_files_and_repositories(self):
        await self.tool("apply_template", project="Test", template="webapp")
        await asyncio.gather(*webapp._tasks)
        folder = Path(self.project["folder"])
        items = self.items(self.project["id"])
        self.assertEqual(sorted(g["name"] for g in store.list_groups()), ["App", "Build", "Improvement", "Intake"])
        self.assertTrue(all(n["group_id"] for n in items.values()))
        self.assertTrue(items["web"]["autostart"] and items["worker"]["autostart"])
        self.assertTrue(items["Intake Agent"]["show_tab"])
        self.assertEqual(items["Intake Agent"]["tab_name"], "Intake")
        self.assertEqual(items["Monday morning"]["cron"], "0 8 * * 1")
        self.assertIn("/api", self.sent[0][1])
        for path in ("Improvements.md", "README.md", "project/README.md", "project/test.sh", "project/web/run.sh", ".git", "project/.git"):
            self.assertTrue((folder / path).exists(), path)
        self.assertIn("/project/", (folder / ".gitignore").read_text())
        _, tracked, _ = await webapp.repositories.run_git(folder, "ls-files")
        self.assertIn("Improvements.md", tracked)
        self.assertFalse([f for f in tracked.split() if f.startswith("project/")])
        _, dirty, _ = await webapp.repositories.run_git(folder, "status", "--porcelain")
        self.assertEqual(dirty, "")  # the first commit has everything
        inbox = (await self.client_get(f"/api/projects/{self.project['id']}/inbox"))["items"]
        self.assertEqual([(i["name"], i["type"]) for i in inbox], [("CR-make-it-yours.md", "Backlog")])
        first = (folder / "inbox/open/CR-make-it-yours.md").read_text()
        self.assertIn(f"]({webapp._app_url(int(items['web']['open_url'].rstrip('/').rsplit(':', 1)[1]))})", first)
        self.assertEqual(webapp._read_favorites(folder), ["README.md", "Improvements.md"])

        # applying again (e.g. after a failed set-up) adds nothing twice
        await self.tool("apply_template", project="Test", template="webapp")
        await asyncio.gather(*webapp._tasks)
        self.assertEqual(len(self.items(self.project["id"])), len(items))
        self.assertEqual(len(store.list_groups()), 4)

    async def test_groups_do_not_overlap(self):
        await self.tool("apply_template", project="Test", template="webapp")
        await asyncio.gather(*webapp._tasks)
        rects = [(g["x"], g["y"], g["width"], g["height"]) for g in store.list_groups()]
        for i, (x, y, w, h) in enumerate(rects):
            for ox, oy, ow, oh in rects[i + 1:]:
                self.assertFalse(x < ox + ow and ox < x + w and y < oy + oh and oy < y + h, rects)

    async def test_a_used_code_folder_is_refused(self):
        code = Path(self.project["folder"]) / "project"
        code.mkdir()
        (code / "keep.txt").write_text("mine")
        with self.assertRaises(webapp.TemplateError):
            webapp.check_folder(Path(self.project["folder"]))
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
