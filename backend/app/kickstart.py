"""Project kick starts: create a project from something and let the assistant set it up.

A kick start has form fields (shown in the New project dialog), a prepare step that fills
the project folder before the project is created, and a task for the configuration
assistant, which then analyses the folder and creates a first set of nodes and triggers.

webapp: a template (app/webapp.py): fixed board and files, apps created with the current scaffolders.
github: clone a repository, then build / run / test / developer nodes and the loop between them.
"""

import asyncio
import os
import re
from pathlib import Path

from . import webapp

CLONE_TIMEOUT = 300

KICKSTARTS = [
    {
        "id": webapp.ID,
        "title": webapp.TITLE,
        "description": webapp.DESCRIPTION,
        "fields": [],
        "template": True,  # nodes and files come from code (app/webapp.py), not from a task
    },
    {
        "id": "github",
        "title": "GitHub repository",
        "description": "Check a repository out into the project folder; the assistant analyses it and sets up build, run, test and a Claude developer agent.",
        "fields": [{"name": "url", "label": "Repository", "placeholder": "https://github.com/owner/repo"}],
    },
]

# owner/repo, optionally .git, optionally followed by a path (…/tree/main) or query for https links
_GITHUB = re.compile(r"^(?:https://github\.com/|git@github\.com:)([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:[/?#].*)?$")


class KickstartError(ValueError):
    pass


def get(kind: str) -> dict:
    k = next((k for k in KICKSTARTS if k["id"] == kind), None)
    if not k:
        raise KickstartError(f"Unknown kick start {kind!r}")
    return k


def github_repo(url: str) -> tuple[str, str, str]:
    """(clone url, owner, repo) of a GitHub address; https or git@ form."""
    m = _GITHUB.match((url or "").strip())
    if not m:
        raise KickstartError("Enter a GitHub repository address, e.g. https://github.com/owner/repo")
    owner, repo = m.group(1), m.group(2)
    if set(owner) <= {"."} or set(repo) <= {"."} or (url.strip().startswith("git@") and "/" in url.strip()[len("git@github.com:") :].split("/", 1)[1]):
        raise KickstartError("Enter a GitHub repository address, e.g. https://github.com/owner/repo")
    clone = f"git@github.com:{owner}/{repo}.git" if url.strip().startswith("git@") else f"https://github.com/{owner}/{repo}.git"
    return clone, owner, repo


def checkout_dir(params: dict) -> str:
    """The subfolder of the project folder the repository goes into; default: its name."""
    name = (params.get("dir") or "").strip() or github_repo(params.get("url", ""))[2]
    if "/" in name or "\\" in name or "\0" in name or name in (".", "..", ".agentsproject", ".git"):
        raise KickstartError("The checkout subfolder is a single folder name, e.g. myproject")
    return name


def default_name(kind: str, params: dict) -> str:
    if kind == "github":
        return github_repo(params.get("url", ""))[2]
    return ""


async def prepare(kind: str, params: dict, folder: Path) -> None:
    """Fill the project folder before the project is created. GitHub: the repository is cloned
    into a subfolder of it, which must be new or empty; the rest of the folder stays as it is."""
    get(kind)
    if folder.exists() and not folder.is_dir():
        raise KickstartError(f"{folder} is not a folder")
    if kind == webapp.ID:
        try:
            webapp.check_folder(folder)
            webapp.check_agents()
        except webapp.TemplateError as e:
            raise KickstartError(str(e))
        folder.mkdir(exist_ok=True)
    if kind == "github":
        clone, _, _ = github_repo(params.get("url", ""))
        target = folder / checkout_dir(params)
        if target.is_symlink() or target.exists() and (not target.is_dir() or any(target.iterdir())):
            raise KickstartError(f"{target} already exists and is not empty: pick another subfolder")
        env = os.environ | {"GIT_TERMINAL_PROMPT": "0", "GIT_SSH_COMMAND": "ssh -o BatchMode=yes"}
        proc = await asyncio.create_subprocess_exec(
            "git", "clone", "--quiet", "--", clone, str(target),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=env,
        )
        try:
            _, err = await asyncio.wait_for(proc.communicate(), CLONE_TIMEOUT)
        except asyncio.TimeoutError:
            proc.kill()
            raise KickstartError(f"git clone took longer than {CLONE_TIMEOUT // 60} min")
        if proc.returncode != 0:
            lines = [ln for ln in err.decode(errors="replace").splitlines() if ln.strip()]
            detail = lines[-1] if lines else f"exit code {proc.returncode}"
            if "could not read Username" in detail or "Authentication failed" in detail or "Repository not found" in detail:
                detail += " (private repository? the server needs git access to it)"
            raise KickstartError(f"git clone failed: {detail}")


def task(kind: str, params: dict, project: dict) -> tuple[str, str]:
    """(prompt for the assistant, short text shown in the chat)."""
    if kind == "github":
        clone, owner, repo = github_repo(params.get("url", ""))
        sub = checkout_dir(params)
        shown = f"Kick start: analyse {owner}/{repo} and set up a first set of nodes."
        prompt = f"""Project kick start. The repository {clone} was just cloned into the
subfolder `{sub}/` of this project's folder ({project['folder']}). The code lives there; the project
folder around it is for the process (inbox, documents). Shell nodes (install, build, run, test) get the
workdir `{sub}`. Claude agents keep the project folder as workdir, so they reach both: say in their
prompt that the code and its git repository are in `{sub}/`, to read `{sub}/CLAUDE.md` or `{sub}/README.md`
first and to run git and project commands there.

1. Analyse it: read the README and the manifests and scripts (package.json, pyproject.toml, requirements*.txt,
   Cargo.toml, go.mod, Makefile, Dockerfile, CI workflows in .github/workflows, ...) and look at the source and
   test layout. Work out exactly how to install dependencies, build, run (dev server or app) and test it.

2. Create a first set of nodes and triggers in this project with the agents tools. Do not run any of them.
   - shell job "install" when dependencies need installing (e.g. npm install, pip install -r ...)
   - shell job "build" when there is a build step
   - shell service "run" that starts the app or dev server
   - shell job "test" when there are tests (or a lint/type check as a stand-in)
   - Claude agent "developer" (type claude) for code changes. Its prompt.md describes the project in a few
     lines (what it is, stack, where things are, how to build, run and test) and asks it to keep changes
     small, run the tests and say what it changed.
   - triggers for the loop: after developer → build (or test if there is no build step); after build → test.
     Only connect what makes sense for this project.
   Use the project's own documented commands (npm scripts, make targets, ...); don't invent scripts. Name
   nodes in lower case as above. When everything is created, call auto_layout.

3. Finish with a short summary: what the project is, the nodes and triggers you created, and what to do first
   (e.g. run install, then start run, and where the app will be reachable)."""
        return prompt, shown
    raise KickstartError(f"Unknown kick start {kind!r}")
