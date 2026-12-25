import unittest

from app import kickstart

URL = {"url": "https://github.com/owner/myproject"}


class CheckoutFolderTest(unittest.TestCase):
    def test_defaults_to_repository_name(self):
        self.assertEqual(kickstart.checkout_dir(URL), "myproject")
        self.assertEqual(kickstart.checkout_dir(URL | {"dir": "code"}), "code")

    def test_stays_inside_the_project_folder(self):
        for bad in ("..", ".", "a/b", "/tmp", ".git", ".agentsproject"):
            with self.assertRaises(kickstart.KickstartError, msg=bad):
                kickstart.checkout_dir(URL | {"dir": bad})

    def test_task_points_nodes_at_the_subfolder(self):
        prompt, _ = kickstart.task("github", URL, {"folder": "/x/myfolder"})
        self.assertIn("workdir `myproject`", prompt)
        self.assertIn("Claude agents keep the project folder", prompt)


if __name__ == "__main__":
    unittest.main()
