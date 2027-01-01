import shlex
import unittest
from unittest.mock import patch

from app import agent_context, copilot, headless, sessions, store


class AgentContextTests(unittest.TestCase):
    def setUp(self):
        p = patch.object(store, "get_project", lambda pid: {"id": pid, "name": "Demo", "folder": "/tmp"} if pid else None)
        p.start()
        self.addCleanup(p.stop)

    def agent(self, **more):
        return {"id": "", "name": "helper", "project_id": "p1", "mode": "terminal", "command": "claude"} | more

    def test_live_agents_learn_where_they_are_without_getting_tools(self):
        argv = shlex.split(sessions.with_intro("claude", self.agent(system="Be brief.", greet=True)))
        added = argv[argv.index("--append-system-prompt") + 1]
        self.assertIn('the project "Demo"', added)
        self.assertTrue(added.endswith("Be brief."))
        self.assertEqual(argv[-1], sessions.GREETING)
        self.assertFalse([a for a in argv if "mcp" in a])

    def test_greeting_without_intro_stays_the_prompt(self):
        argv = shlex.split(sessions.with_intro("claude", self.agent(prompt="Ask me.", greet=True)))
        self.assertEqual(argv[-1], "Ask me.")

    def test_configuring_agent_gets_the_board_tools(self):
        argv = shlex.split(sessions.with_intro("claude", self.agent(configure=True, greet=True, prompt="Hi")))
        self.assertTrue([a for a in argv if a.startswith("--mcp-config=")])
        self.assertEqual(argv[-1], "Hi")  # the flag does not swallow the opening message
        self.assertNotIn("--strict-mcp-config", argv)

        run = headless.build_argv(self.agent(mode="headless", configure=True, allowed_tools="Bash(ls)"), None, "s")
        self.assertEqual(run[-2:], ["--allowedTools", "Bash(ls) mcp__agents"])
        self.assertIn("project id p1", run[run.index("--append-system-prompt") + 1])

        gh = copilot.build_argv(self.agent(mode="github", command="copilot", configure=True), None, "s")
        self.assertIn("--additional-mcp-config", gh)
        self.assertIn("agents", gh)

    def test_other_runs_are_unchanged(self):
        self.assertEqual(agent_context.instructions(self.agent(mode="headless", system="Only this.")), "Only this.")
        self.assertNotIn("--append-system-prompt", headless.build_argv(self.agent(mode="headless"), None, "s"))


if __name__ == "__main__":
    unittest.main()
