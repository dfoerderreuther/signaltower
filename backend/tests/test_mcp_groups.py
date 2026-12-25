import unittest

from app import store
from tests import test_mcp_lifecycle as base


class McpGroupTests(unittest.IsolatedAsyncioTestCase):
    """Groups through the MCP tools: create with members, add on create, move in and out, delete."""

    setUp = base.McpLifecycleTests.setUp  # same fixture (temp project, MCP calls go to the app in process)
    tool = base.McpLifecycleTests.tool

    async def test_group_flow(self):
        for name in ("Writer", "Reviewer", "Deploy"):
            await self.tool("create_node", project="Test", name=name, type="shell_job", command="true")
        await self.tool("create_trigger", project="Test", when="after", source="Writer", targets=["Reviewer"], name="Written")

        g = await self.tool("create_group", project="Test", name="Review", members=["Writer", "Reviewer", "Written"],
                            description="Writing and review")
        self.assertEqual(sorted(g["members"]), ["Reviewer", "Writer", "Written"])
        group = store.get_group(g["id"])
        nodes = {n["name"]: n for n in [*store.list_agents(), *store.list_triggers()] if n["project_id"] == self.project["id"]}
        # laid out inside along the trigger: Writer, then the trigger, then Reviewer, left to right
        self.assertLess(nodes["Writer"]["board_x"], nodes["Written"]["board_x"])
        self.assertLess(nodes["Written"]["board_x"], nodes["Reviewer"]["board_x"])
        for n in ("Writer", "Written", "Reviewer"):
            self.assertEqual(nodes[n]["group_id"], g["id"])
            self.assertGreaterEqual(nodes[n]["board_y"], store.GROUP_PAD[1])
            self.assertLessEqual(nodes[n]["board_x"] + 190, group["width"])
        self.assertIsNone(nodes["Deploy"]["group_id"])

        added = await self.tool("create_node", project="Test", name="Fixer", type="shell_job", command="true", group="Review")
        self.assertEqual(added["group"], "Review")
        fixer = store.get_node(added["id"])
        self.assertEqual(fixer["group_id"], g["id"])
        self.assertGreater(fixer["board_y"], nodes["Writer"]["board_y"])  # below the members already inside

        project = await self.tool("get_project", project="Test")
        self.assertEqual(project["groups"][0]["name"], "Review")
        self.assertEqual({n["name"]: n.get("group") for n in project["nodes"]}["Writer"], "Review")

        before = store.get_node(nodes["Reviewer"]["id"])
        g = await self.tool("update_group", project="Test", group="Review", remove=["Reviewer"], name="Writing")
        self.assertEqual(g["name"], "Writing")
        self.assertNotIn("Reviewer", g["members"])
        after = store.get_node(nodes["Reviewer"]["id"])
        self.assertIsNone(after["group_id"])
        self.assertEqual(after["board_x"], before["board_x"] + group["x"])  # same place on the board

        await self.tool("delete_group", project="Test", group="Writing")
        self.assertEqual([x for x in store.list_groups() if x["project_id"] == self.project["id"]], [])
        self.assertIsNone(store.get_node(nodes["Writer"]["id"])["group_id"])

    async def test_to_inbox_and_workdir_change(self):
        await self.tool("create_node", project="Test", name="Intake", type="shell_job", command="true", workdir="code")
        node = await self.tool("update_node", node="Intake", project="Test", workdir=".")
        self.assertEqual(store.get_node(node["id"])["workdir"], ".")
        t = await self.tool("create_to_inbox", project="Test", source="Intake", item_type="backlog")
        self.assertEqual(t["to_inbox"]["type"], "backlog")


if __name__ == "__main__":
    unittest.main()
