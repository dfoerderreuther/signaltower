import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import scheduler, triggers


class BacklogTests(unittest.TestCase):
    def setUp(self):
        triggers._backlog.clear()

    def test_counts_files_in_the_queue_folder_oldest_first(self):
        with tempfile.TemporaryDirectory() as root:
            q = Path(root, "implement/queue")
            q.mkdir(parents=True)
            for i, name in enumerate(["b.md", "a.md", "notes.txt"]):
                f = q / name
                f.write_text("x")
                import os
                os.utime(f, (1000 + i, 1000 + i))
            Path(root, "other.md").write_text("x")  # outside the queue folder
            t = {"id": "t", "when": "watch", "pattern": "implement/queue/*.md", "project_id": "p"}
            with patch.object(triggers.store, "get_project", return_value={"folder": root}):
                out = triggers.backlog(t)
        self.assertEqual(out["count"], 2)
        self.assertEqual(len(out["files"]), 2)

    def test_after_trigger_counts_in_the_source_folder(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, "implement/queue").mkdir(parents=True)
            Path(root, "implement/queue/cr.md").write_text("x")
            t = {"id": "after", "when": "after", "source_id": "s", "pattern": "implement/queue/*.md", "project_id": "p"}
            with patch.object(triggers.store, "get_agent", return_value={"id": "s", "home_dir": root}):
                self.assertEqual(triggers.backlog(t), {"count": 1, "files": ["implement/queue/cr.md"]})

    def test_no_backlog_without_a_folder_or_for_other_kinds(self):
        for t in ({"id": "a", "when": "watch", "pattern": "*.md", "project_id": "p"},
                  {"id": "b", "when": "schedule", "pattern": "out/*.md", "project_id": "p"},
                  {"id": "c", "when": "after", "pattern": "out/*.md", "project_id": "p", "to_inbox": {"type": "x"}}):
            with self.subTest(t=t["id"]):
                self.assertIsNone(triggers.backlog(t))


class WaitingTests(unittest.IsolatedAsyncioTestCase):
    async def test_runs_behind_the_current_one_are_listed_until_they_start(self):
        release = asyncio.Event()
        node = {"id": "n", "mode": "shell", "run": "job", "command": "x"}

        async def slow_shell(_node, _env):
            await release.wait()
            return "started"

        with patch.object(scheduler.store, "get_agent", return_value=node), \
             patch.object(scheduler.store, "project_paused", return_value=False), \
             patch.object(scheduler.providers, "disabled_reason", return_value=None), \
             patch.object(scheduler.history, "expect"), \
             patch.object(scheduler, "_run_shell", slow_shell):
            first = asyncio.create_task(scheduler.run_prompt("n", source="manual"))
            await asyncio.sleep(0)
            second = asyncio.create_task(scheduler.run_prompt("n", source="trigger Queued CR"))
            third = asyncio.create_task(scheduler.run_prompt("n", source="schedule"))
            await asyncio.sleep(0.01)
            self.assertEqual([w["source"] for w in scheduler.waiting("n")], ["trigger Queued CR", "schedule"])
            release.set()
            await asyncio.gather(first, second, third)
        self.assertEqual(scheduler.waiting("n"), [])


if __name__ == "__main__":
    unittest.main()
