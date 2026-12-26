"""The "Web App" template: a React web app and a Cloudflare Worker, with a development process.

The board (groups, nodes, triggers) and the process files are created here, the same every time.
The two apps are not shipped with Signal Tower: a one-off assistant run creates
them with the current official scaffolders, so a new project starts on current software. After it,
`finish` adds the scripts, makes the git repositories and starts the two servers.

Layout of the project folder:
    project/          the code, its own git repository (committed by the Deploy node)
    project/web       React (Vite)
    project/worker    Cloudflare Worker
    inbox/ backlog/ changes/  the process, in the project folder's own repository
"""

import asyncio
import logging
import socket
from pathlib import Path

import httpx

from . import assistant, providers, repositories, store
from .config import HTTPS, REMOTE_HOSTS
from .files import _read_favorites, _write_favorites

log = logging.getLogger("signaltower.webapp")

ID = "webapp"
TITLE = "Web App"
DESCRIPTION = (
    "React web app and Cloudflare Worker in project/, started by two shell nodes, with an intake → implement → test "
    "→ review → commit process and weekly improvement proposals."
)
APPS = ("web", "worker")
START_WAIT = 90  # seconds to wait for the servers before the first backlog item appears
_tasks: set[asyncio.Task] = set()


class TemplateError(ValueError):
    pass


def check_folder(folder: Path) -> None:
    """A folder the template can be set up in: project/ must be missing or empty."""
    code = folder / "project"
    if code.is_symlink() or code.exists() and (not code.is_dir() or any(code.iterdir())):
        raise TemplateError(f"{code} already exists and is not empty")


def check_agents(provider: str | None = None) -> None:
    for p in ("claude", provider or providers.settings()["assistant_provider"]):
        if not providers.enabled(p):
            raise TemplateError(f"The template needs the {p} agents: enable them in Settings → Agents")


# --- texts -----------------------------------------------------------------------------
INTAKE_SYSTEM = """You are the Intake Agent of this project. You turn what the user wants into backlog documents;
you do not change code.

Greet the user briefly and ask what they would like to change. Ask short follow-up questions until you
know: what should happen, why, how to tell that it works, and what is out of scope. Read the code in
`project/` when it helps you ask better questions.

Then write one file per request to `inbox/open/CR-<short-name>.md`:

---
type: Backlog
---
# <title>
## Goal
## Details
## Done when
## Out of scope

Tell the user it is in the Inbox for approval. Don't create a file the user has not agreed to."""

INTAKE_PROMPT = "Greet me and ask what I want to change or add."

IMPLEMENT_PROMPT = """You implement approved backlog items. The code is in `project/` (`web/`: React with Vite,
`worker/`: Cloudflare Worker), its own git repository. Read `project/README.md` first. The Deploy node
commits: never run git commit or push.

When asked to implement an item:
1. Make the change, small and focused, and add or update tests for it.
2. Move the item from `backlog/approved/` to `backlog/done/`.
3. Write `changes/ready-for-test.md` (a few lines: what changed). This starts the test node, which runs
   the full test suite. Do not write the change log yet.

The test node's result comes back to you as a new message."""

IMPLEMENT_ITEM = "Implement the approved backlog item {file}."

PASSED_PROMPT = """The full test suite passed ({file}). Now write the change log for review.

Keep one file, `inbox/open/CHANGELOG.md`: add to it if it is there (several items collect in one change
log until it is approved), else create it:

---
type: Changelog
---
# Changes
## <title of the item>
- what changed, and how to check it by hand

If `changes/rework/` has files, carry their entries over into the change log, say how the review notes
were handled, and delete those files."""

FAILED_PROMPT = """The test run failed ({file}). Read the log, fix the cause (don't weaken or delete tests to get
them passing), then write `changes/ready-for-test.md` again. If this is the third failure in a row for
the same problem, stop instead and explain what is wrong."""

REWORK_PROMPT = """The change log was sent back with review notes: {file}. Do what the notes ask, then write
`changes/ready-for-test.md`. Keep that file in `changes/rework/` until the tests have passed."""

DEPLOY_PROMPT = """You commit approved changes. The repository is `project/` (run git with `git -C project`).

The approved change log is {file}.
1. `git -C project status` to see what changed. Commit all of it, with a short subject and the change log
   entries as the body.
2. If the repository has a remote (`git -C project remote`), push. Else don't.
3. Move the change log to `changes/deployed/CHANGELOG-<date>-<time>.md`.

Don't change code, don't rewrite history, don't deploy to any hosting. If something is off, say so and
leave the change log where it is."""

IMPROVE_PROMPT = """You propose improvements; you do not change code.

Read `Improvements.md` for the topics to look at, then the code in `project/`. Skip anything already in
`inbox/open/` or under `backlog/` (approved, done, later, rejected).

Write at most 3 proposals, the most valuable first, one file each to `inbox/open/CR-<short-name>.md`:

---
type: Backlog
---
# <title>
## Why (which topic in Improvements.md, what you found, where)
## Details
## Done when

If nothing is worth doing, write no file and say so."""

FIRST_ITEM = """---
type: Backlog
---
# Congrats, your web app is running!

Have a look: [open your web app]({url}) (⌘ or Ctrl + click)

Let's make your first change. What is your first name, and your favorite color?

- First name: 
- Favorite color: 

Type your answers right here (they save by themselves), then press **Approve** and watch your process
build it.

## Goal
The app greets you by name and wears your color.

## Done when
- The worker's hello message includes the first name, e.g. "Hello Alex from the worker".
- The web page uses the favorite color *as a color* (heading and an accent or background, readable on it);
  the color's name is not written on the page. Any way of naming a color is fine: turn it into a CSS color.
- The tests cover both.

If a line above is still empty, change nothing: say which one is missing and put this item back into
`inbox/open/`.
"""

IMPROVEMENTS_MD = """# Improvements

The Improvement Agent reads this every Monday morning and proposes at most 3 backlog items.
Edit it: add, remove or reorder topics.

## Topics
- **Accessibility**: keyboard use, labels, contrast.
- **Performance**: bundle size, loading, needless requests.
- **Error handling**: what the user sees when the worker fails or is slow.
- **Tests**: behaviour that is not covered yet.

## More to try
- SEO: title, description, social preview, sitemap.
- Security: dependencies (`npm audit`), headers, input validation.
- Legal: imprint, privacy policy, cookie consent, licences of dependencies.
"""


def _readme(name: str, web: int, worker: int) -> str:
    return f"""# {name}

A React web app and a Cloudflare Worker, with a development process run by agents in Signal Tower.

## What is here
| Path | What |
| --- | --- |
| `project/` | The code, in its own git repository |
| `project/web/` | React app (Vite), http://localhost:{web} |
| `project/worker/` | Cloudflare Worker, http://localhost:{worker} |
| `inbox/open/` | Documents waiting for your review |
| `backlog/` | Approved, done, postponed and rejected items |
| `changes/` | Test results and change logs |
| `Improvements.md` | What the Improvement Agent looks at |

## The process
1. **Intake** (tab "Intake"): say what you want; the agent writes a backlog item.
2. **Inbox**: *Approve* the item, or keep it for *Later*, or *Reject* it.
3. **Implementation** changes the code; **test** runs the full suite. Failures go back to Implementation.
4. When the tests pass, the change log appears in the Inbox. *Approve*, send it back with notes
   (*Rework*: write them into the document first), or *Reject*.
5. **Deploy** commits `project/` (and pushes, if it has a remote).

This process is an example. Make it your own: change the steps, agents and prompts to fit your work
and your team.

Every Monday at 8:00 the **Improvement Agent** proposes backlog items from `Improvements.md`.

## Start here
1. The nodes *web* and *worker* run the two apps; they install dependencies and start by themselves.
2. Open the **Inbox**: your first change waits there. Answer its two questions, then *Approve*.
3. After that, open the **Intake** tab and ask for a change of your own.

## Two repositories
The project folder holds the process (configuration, inbox, backlog); the Sync button handles it.
`project/` is the code; the Deploy node commits it. Neither has a remote yet.

## Deployment
Nothing is deployed to any hosting. Add a remote to `project/` and, for example, a GitHub Actions
workflow that builds and deploys on push.

## What could be next
- More agents like the Improvement Agent, each with its own list and schedule: SEO, legal, security,
  dependency updates, content.
- A node per feature area you keep coming back to (e.g. translations, analytics, design review).
- A review agent between test and change log.

Ask the assistant next to the board to add any of these.
"""


def _code_readme(web: int, worker: int) -> str:
    return f"""# Code

- `web/`: React with Vite, port {web}; `/api/*` is proxied to the worker.
- `worker/`: Cloudflare Worker, port {worker}; runs locally, no account needed.

In each: `./install.sh` installs, `./run.sh` installs and runs, `npm test` tests.
`./test.sh` here runs the tests of both.
"""


TEST_SH = """#!/bin/sh
# Full test run of web and worker. Writes changes/tests-passed.md or changes/tests-failed.log
# in the project folder; triggers on the board react to these.
cd "$(dirname "$0")/.." || exit 1
export CI=true
mkdir -p changes
rm -f changes/tests-passed.md changes/tests-failed.log
log=$(mktemp)
failed="$log.failed"
for app in web worker; do
  echo "== $app"
  (cd "project/$app" && npm install --no-audit --no-fund && npm test) || touch "$failed"
done 2>&1 | tee "$log"
if [ -e "$failed" ]; then
  mv "$log" changes/tests-failed.log
  rm -f "$failed"
  exit 1
fi
printf 'All tests passed: %s\\n' "$(date '+%Y-%m-%d %H:%M:%S')" > changes/tests-passed.md
rm -f "$log"
"""

INSTALL_SH = """#!/bin/sh
cd "$(dirname "$0")" && npm install
"""


def _run_sh(app: str, port: int) -> str:
    return f"""#!/bin/sh
# SIGNALTOWER_BIND_HOST is set when Signal Tower is used from other devices: listen for them too
cd "$(dirname "$0")" && ./install.sh && exec npm run dev -- --port {port} --strictPort ${{SIGNALTOWER_BIND_HOST:+--host "$SIGNALTOWER_BIND_HOST"}}
"""


def scaffold_prompt(web: int, worker: int) -> str:
    return f"""Set up the two apps of this project. The board and the process are already there: don't change
nodes or triggers. Work in `project/`; `project/web` and `project/worker` exist and are empty.

Use the current official scaffolders, so the project starts on current software. These worked recently;
if one is retired or changed, find the current official way and use that:
- web: in `project/`, `npm create vite@latest web -- --template react-ts --no-interactive`
- worker (Cloudflare Worker, TypeScript): in `project/`, `CI=true npx cf@latest init worker --package-manager npm`

Then:
- worker: `GET /api/hello` returns JSON `{{"message": "Hello from the worker"}}`, with a test. `npm test`
  runs the tests once. It must run locally without a Cloudflare account.
- web: replace the demo page with a small one: a "Hello World" heading and the message fetched from
  `/api/hello`. In the Vite config proxy `/api` to the worker on port {worker} (see below). Add vitest with
  Testing Library, one test for the page, and `"test": "vitest run"`.
- https, in the Vite config of both apps: when the environment variables SIGNALTOWER_HTTPS_CERT and
  SIGNALTOWER_HTTPS_KEY are set (paths to a certificate and key), serve with them (`server.https`, read
  the files), else plain http. The web app's proxy then targets `https://localhost:{worker}` with
  `secure: false`, else `http://localhost:{worker}`. Don't copy the certificate into the project.
- In both: `npm install`, then run `npm test` and fix what fails. `npm run dev -- --port N` must start
  each app (ports: web {web}, worker {worker}). If you start a server to check it, stop it again.

Don't run git, don't write install or run scripts, don't deploy. End with two or three lines: versions
used, test results, anything that did not work."""


# --- set up ----------------------------------------------------------------------------
def _port(start: int, taken: set[int]) -> int:
    for port in range(start, start + 500):
        if port in taken:
            continue
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
        return port
    raise TemplateError(f"No free port from {start}")


def _ports(project_id: str) -> tuple[int, int]:
    """(web, worker): the ports this project's nodes already use, else two free ones."""
    own, taken = {}, set()
    for n in store.list_agents():
        tail = (n.get("open_url") or "").rstrip("/").rsplit(":", 1)[-1]
        if tail.isdigit():
            taken.add(int(tail))
            if n["project_id"] == project_id and n["name"] in APPS:
                own[n["name"]] = int(tail)
    return own.get("web") or _port(5173, taken), own.get("worker") or _port(8787, taken)


def _write(path: Path, text: str, executable: bool = False) -> None:
    """Create a file; one that is there already stays as it is."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as f:
            f.write(text)
    except FileExistsError:
        return
    if executable:
        path.chmod(0o755)


async def _board(project: dict, web: int, worker: int) -> None:
    """Groups, nodes and triggers. What exists by name is kept, so applying again is harmless."""
    from . import main  # the API's own functions, so everything is validated like in the browser

    pid, folder = project["id"], Path(project["folder"])

    def existing() -> dict[str, dict]:
        return {n["name"]: n for n in [*store.list_agents(), *store.list_triggers()] if n["project_id"] == pid}

    async def node(name: str, sub: str = "", **fields) -> str:
        if name in existing():
            return existing()[name]["id"]
        body = main.AgentCreate(project_id=pid, name=name, home_dir=str(folder / sub), create_home=True, **fields)
        return (await main.create_agent(body, {}))["id"]

    async def trigger(name: str, **fields) -> str:
        if name in existing():
            return existing()[name]["id"]
        return (await main.create_trigger(main.TriggerCreate(project_id=pid, name=name, **fields), {}))["id"]

    def agent(mode: str, model: str, prompt: str, permission: str = "auto", **more) -> dict:
        return {"mode": mode, "run": None, "model": model, "prompt": prompt, "permission_mode": permission, **more}

    def shell(command: str, run: str, **more) -> dict:
        return {"mode": "shell", "run": run, "command": command, **more}

    # App
    scheme = "https" if HTTPS and REMOTE_HOSTS else "http"  # the servers then use the console's certificate
    app = [await node(name, f"project/{name}", color="#4dd8ff", open_url=f"{scheme}://localhost:{port}",
                      **shell("./run.sh", "service"))
           for name, port in (("web", web), ("worker", worker))]

    # Intake
    intake = await node("Intake Agent", color="#d4ff5c", **agent(
        "terminal", "sonnet", INTAKE_PROMPT, "acceptEdits", system=INTAKE_SYSTEM, greet=True, show_tab=True, tab_name="Intake"))
    backlog_actions = [{"name": "Approve", "folder": "backlog/approved"}, {"name": "Later", "folder": "backlog/later"},
                       {"name": "Reject", "folder": "backlog/rejected"}]
    intake_items = await trigger("To inbox: Backlog", when="after", source_id=intake, pattern="inbox/open/CR-*.md",
                                 to_inbox={"type": "Backlog", "actions": backlog_actions})

    # Build
    implement = await node("Implementation", color="#ffb84d", **agent("headless", "opus", IMPLEMENT_PROMPT))
    test = await node("test", color="#5cf2a5", **shell("./project/test.sh", "job"))
    deploy = await node("Deploy", color="#b18cff", **agent("headless", "haiku", "Commit the approved changes in changes/approved/."))
    build = [
        await trigger("backlog approved", when="watch", pattern="backlog/approved/*.md", target_ids=[implement], prompt=IMPLEMENT_ITEM),
        implement,
        await trigger("ready for test", when="after", source_id=implement, pattern="changes/ready-for-test.md", target_ids=[test]),
        test,
        await trigger("tests passed", when="after", source_id=test, pattern="changes/tests-passed.md", target_ids=[implement], prompt=PASSED_PROMPT),
        await trigger("tests failed", when="after", source_id=test, pattern="changes/tests-failed.log", target_ids=[implement], prompt=FAILED_PROMPT),
        await trigger("To inbox: Changelog", when="after", source_id=implement, pattern="inbox/open/CHANGELOG.md", to_inbox={
            "type": "Changelog", "actions": [{"name": "Approve", "folder": "changes/approved"},
                                             {"name": "Rework", "folder": "changes/rework"},
                                             {"name": "Reject", "folder": "changes/rejected"}]}),
        await trigger("sent back", when="watch", pattern="changes/rework/*.md", target_ids=[implement], prompt=REWORK_PROMPT),
        await trigger("changelog approved", when="watch", pattern="changes/approved/*.md", target_ids=[deploy], prompt=DEPLOY_PROMPT),
        deploy,
    ]

    # Improvement
    improver = await node("Improvement Agent", color="#ff7ad9", **agent("headless", "sonnet", IMPROVE_PROMPT))
    improve = [
        await trigger("Monday morning", when="schedule", cron="0 8 * * 1", target_ids=[improver]),
        improver,
        await trigger("To inbox: Improvements", when="after", source_id=improver, pattern="inbox/open/CR-*.md",
                      to_inbox={"type": "Backlog", "actions": backlog_actions}),
    ]

    groups = {g["name"]: g["id"] for g in store.list_groups() if g["project_id"] == pid}
    made = {}
    for name, color, members, description in (
        ("App", "#4dd8ff", app, "The running web app and worker."),
        ("Intake", "#d4ff5c", [intake, intake_items], "Say what you want; approve it in the Inbox."),
        ("Build", "#ffb84d", build, "Implement, run all tests, review the change log in the Inbox, commit."),
        ("Improvement", "#ff7ad9", improve, "Weekly proposals from Improvements.md."),
    ):
        if name in groups:
            continue
        g = store.create_group(pid, {"name": name, "color": color, "x": 0, "y": 0, "width": 280, "height": 140,
                                     "description": description})
        store.set_group_members(g["id"], members, arrange=True)
        if name == "Build":
            _place_build(g["id"], project["id"])
        made[name] = store.get_group(g["id"])
    if len(made) == 4:  # inputs above the build flow, roughly as wide as high: it fits the board area
        x, y, gap = 60, 60, 60
        second = y + made["Intake"]["height"] + gap
        for name, gx, gy in (
            ("Intake", x, y),
            ("App", x + made["Intake"]["width"] + gap, y),
            ("Improvement", x, second),
            ("Build", x, second + made["Improvement"]["height"] + gap),
        ):
            store.update_group(made[name]["id"], {"x": gx, "y": gy})


# Build by hand (x, y inside the group). Links leave a card right or bottom and enter left or top, so
# the two test results sit above the flow: they lead back down into Implementation.
BUILD_PLACES = {
    "tests passed": (300, 70), "tests failed": (600, 70),
    "backlog approved": (24, 210), "Implementation": (300, 210), "ready for test": (600, 210), "test": (870, 210),
    "sent back": (24, 340), "To inbox: Changelog": (600, 340),
    "changelog approved": (24, 480), "Deploy": (300, 480),
}


def _place_build(group_id: str, project_id: str) -> None:
    for n in [*store.list_agents(), *store.list_triggers()]:
        if n["project_id"] == project_id and n.get("group_id") == group_id and n["name"] in BUILD_PLACES:
            x, y = BUILD_PLACES[n["name"]]
            store.update_node(n["id"], {"board_x": x, "board_y": y})
    store.fit_group(group_id)

async def apply(project: dict, user_id: str, provider: str | None = None) -> None:
    """Create the board and files, then set the apps up in the background (in the assistant's chat)."""
    provider = provider or providers.settings()["assistant_provider"]
    folder = Path(project["folder"])
    if not any(n["project_id"] == project["id"] and n["name"] in APPS for n in store.list_agents()):
        check_folder(folder)
    check_agents(provider)
    web, worker = _ports(project["id"])
    readme = folder / "README.md"
    if readme.is_file() and readme.read_text(encoding="utf-8") == f"# {project['name']}\n":
        readme.unlink()  # only the placeholder a new project gets
    _write(readme, _readme(project["name"], web, worker))
    _write(folder / "Improvements.md", IMPROVEMENTS_MD)
    favorites = _read_favorites(folder)
    _write_favorites(folder, favorites + [f for f in ("README.md", "Improvements.md") if f not in favorites])
    for sub in ("inbox/open", "backlog", "changes"):
        (folder / sub).mkdir(parents=True, exist_ok=True)
    await _board(project, web, worker)
    task = asyncio.create_task(_set_up(project["id"], user_id, provider, web, worker))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def _set_up(project_id: str, user_id: str, provider: str, web: int, worker: int) -> None:
    say = lambda kind, text: assistant.runner(user_id, project_id, provider).add(kind, text=text)  # noqa: E731
    try:
        result = await assistant.send(user_id, project_id, scaffold_prompt(web, worker), provider=provider,
                                      shown="Web App template: create the web app and the worker with the current scaffolders.")
        project = store.get_project(project_id)
        if not project:
            return
        folder = Path(project["folder"])
        missing = [a for a in APPS if not (folder / "project" / a / "package.json").is_file()]
        if result != "sent" or missing:
            what = f"project/{', project/'.join(missing)} missing" if missing else result
            say("error", f"The apps were not set up ({what}). Ask me to apply the Web App template again.")
            return
        say("info", "Almost there: starting the web app and the worker. Wait with opening them until I say they answer.")
        if await finish(project, web, worker):
            say("info", f"Ready: your web app answers at {_app_url(web)}. Open the Inbox for your first change.")
        else:
            say("info", "The apps are set up, but they don't answer yet. Look at the terminals of the web and worker "
                        "nodes (start them if they are stopped), then reload the page.")
    except Exception as e:  # noqa: BLE001 - background: tell the user in the chat
        log.exception("web app template for %s failed", project_id)
        say("error", f"The template could not be finished: {e}")


async def finish(project: dict, web: int, worker: int) -> bool:
    """After the apps exist: scripts, the two git repositories, start the servers. True once the web
    app answers with the worker's message."""
    from . import main

    folder = Path(project["folder"])
    code = folder / "project"
    for app, port in (("web", web), ("worker", worker)):
        _write(code / app / "install.sh", INSTALL_SH, executable=True)
        _write(code / app / "run.sh", _run_sh(app, port), executable=True)
    _write(code / "test.sh", TEST_SH, executable=True)
    _write(code / "README.md", _code_readme(web, worker))
    repositories.append_ignore(code, ["node_modules/", ".env", ".dev.vars"])

    for n in store.list_agents():
        if n["project_id"] == project["id"] and n["name"] in APPS:
            store.update_node(n["id"], {"autostart": True})
    repositories.ensure_project_ignore(folder)
    repositories.append_ignore(folder, ["/project/", "/changes/tests-passed.md", "/changes/tests-failed.log"])
    await _commit_new(code)
    owner = await repositories.git_root(folder)
    own_repo = not owner or owner == folder.resolve()
    if own_repo:
        await _commit_new(folder)

    ready = False
    if not store.project_paused({"project_id": project["id"]}):
        main._start_automatic(project["id"])
        # through the web server's proxy: both run and can talk to each other
        ready = await _answers(f"{_app_url(web)}api/hello")
    await _first_item(folder, web, own_repo)
    return ready


async def _answers(url: str) -> bool:
    """Wait for a successful reply, at most START_WAIT seconds (the terminals show why there is none)."""
    deadline = asyncio.get_running_loop().time() + START_WAIT
    # verify=False: our own server on this machine, its certificate is not issued for "localhost"
    async with httpx.AsyncClient(verify=False, trust_env=False, timeout=5) as client:
        while asyncio.get_running_loop().time() < deadline:
            try:
                if (await client.get(url)).is_success:
                    return True
            except httpx.HTTPError:
                pass
            await asyncio.sleep(0.5)
    return False


def _app_url(port: int) -> str:
    """An app's address as it is written into the project: always localhost, never this machine's
    name (the file is committed). The browser swaps in the name it reaches the console under."""
    scheme = "https" if HTTPS and REMOTE_HOSTS else "http"
    return f"{scheme}://localhost:{port}/"


async def _first_item(folder: Path, web: int, commit: bool) -> None:
    """The first backlog item, last of all: approving it works right away. Only once, however often
    the set-up runs."""
    item = folder / "inbox" / "open" / "CR-make-it-yours.md"
    if item.exists() or any(folder.glob("backlog/*/CR-make-it-yours*.md")):
        return
    _write(item, FIRST_ITEM.format(url=_app_url(web)))
    if commit:  # so a new project starts in sync
        path = item.relative_to(folder).as_posix()
        await repositories.run_git(folder, "add", "--", path)
        await repositories.run_git(folder, "commit", "-m", "First backlog item", "--", path)


async def _commit_new(root: Path) -> None:
    """git init and a first commit; a repository that already has one is left alone."""
    if not (root / ".git").exists():
        await repositories.run_git(root, "init")
    code, _, _ = await repositories.run_git(root, "rev-parse", "--verify", "HEAD", check=False)
    if code == 0:
        return
    await repositories.run_git(root, "add", "-A", timeout=120)
    await repositories.run_git(root, "commit", "-m", "Initial commit", timeout=120)
