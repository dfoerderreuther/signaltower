import unittest

from app import assistant
from app.headless import build_argv


class DocsChatTests(unittest.TestCase):
    project = {"id": "p1", "name": "Demo", "folder": "/tmp"}

    def test_docs_chat_has_full_access_and_its_own_conversation(self):
        agent = assistant.agent_for("u1", self.project, "claude", "docs")
        self.assertNotEqual(agent["id"], assistant.agent_for("u1", self.project, "claude")["id"])
        argv = build_argv(agent | {"id": ""}, None, "session")
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "bypassPermissions")
        self.assertNotIn("--allowedTools", argv)
        self.assertFalse([a for a in argv if a.startswith("--tools")])

    def test_configuration_assistant_has_full_access_too(self):
        agent = assistant.agent_for("u1", self.project, "claude")
        argv = build_argv(agent | {"id": ""}, None, "session")
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "bypassPermissions")
        self.assertNotIn("--allowedTools", argv)
