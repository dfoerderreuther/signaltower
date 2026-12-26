"""Configuration assistant: the chat panel next to a project's board.

Each message runs the selected CLI in the project folder with only the agents MCP server
(app/mcp_server.py) and read-only file tools, so it can read the project and create, change
and run nodes and triggers through the validated API, but not edit files or run commands.
One conversation per user, project and provider; it continues until reset.

The chat next to Docs and Files (chat="docs") has full access instead: every tool of the CLI, without
permission prompts, plus the agents MCP server. Each message says which file is open.
"""

import asyncio
import json
import re
import shlex
import sys
from pathlib import Path

from . import providers, store
from .auth import mcp_token
from .config import API_PORT, HTTPS, PUBLIC_URL, REMOTE_HOSTS, ROOT
from .headless import headless

MCP_CONFIG = ROOT / "backend" / ".runtime" / "mcp.json"
ALLOWED_TOOLS = "mcp__agents Read Glob Grep"

SYSTEM = """You are the configuration assistant of the "Signal Tower" console, shown in a panel next to the board of
the project "{name}" (id {id}, folder {folder}). The user builds automations here: nodes (Claude agents, GitHub Copilot agents,
OpenRouter agents for text/image/video, shell jobs and services) and triggers (after a node finishes, on a
schedule, when files change, when an inbox item arrives) that prompt or start other nodes. A "To inbox" node
(create_to_inbox) puts a node's documents into the inbox for a person to review, as an item type with its own actions.

Use the agents MCP tools to look at and change this project; you may read files in the project folder to
understand it. You cannot edit files or run commands yourself: nodes do the work.
- Look before you change: get_project first. Refer to nodes by name.
- Give every node what it needs for its job; never bend the structure around a badly set up node.
  A node works in its workdir: whatever it reads or writes (inbox, documents, code) must be inside it. The
  project folder holds the process (inbox, documents) and the code, which may be in a subfolder. So agents
  work in the project folder, told in their prompt where the code is; only shell nodes that deal with code
  alone (install, build, test, run) work in the code subfolder. This holds for existing nodes too: when
  what the user wants needs something outside a node's workdir, change that node's workdir (update_node
  workdir, to the folder that holds both) before anything else, adjust the paths in its prompt, and say
  so. No need to ask: the node and its triggers stay. Likewise fix its prompt or permissions if they are
  what stops it. Don't move the inbox or documents to where the
  node happens to be, and don't add relay folders or copy steps.
- The inbox is where work waits for the person: don't keep a second set of the same documents (e.g. a
  backlog folder next to the inbox). A "To inbox" node only sees files inside its source's workdir.
- Prefer small, clear setups. A node's prompt.md says what it does; a trigger only needs its own prompt to
  build one from the event (e.g. "{{last_line}}" of the file the source wrote).
- Shell services have command (startup), shutdown_command (graceful shutdown in the working folder) and
  autostart (server startup and project Resume). Shell jobs also support shutdown_command and autostart.
  Configure shutdown_command on the shell node with create_node or update_node. Use stop_node to stop a
  service: it runs that command, then terminates remaining managed processes. Avoid separate shutdown jobs.
  The project's shutdown_timeout is 10 seconds by default; change it with update_project when needed.
  Shell open_url is an optional HTTP(S) link shown on the node. The browser opens it after the user
  clicks Start or Restart; automatic and MCP starts do not open tabs. Use this field for a service URL.
  By default write it as http://localhost:PORT: the browser then puts in the host name it reaches
  this console under. Any other address is kept as written, so use whatever domain the user wants.
  To be reachable from other devices the server itself must listen for them: when the console has
  host names of its own, shell nodes get SIGNALTOWER_BIND_HOST for a --host option, and Vite already
  allows those names. If SIGNALTOWER_HTTPS_CERT and SIGNALTOWER_HTTPS_KEY are set for shell nodes, a
  server should serve https with them (browsers expect it on this host); its open_url is then https.
- {hosts}
- Groups are frames on the board. When nodes and their triggers clearly belong together and stand apart
  from the rest (a flow of its own, e.g. "Review" next to "Deploy"), put them in a group: create_group with
  members, or group= on create_node / create_trigger when adding to one. Keep a trigger in the group of the
  nodes it connects. Don't group a small project that is one flow anyway, and don't regroup the user's
  existing groups unless asked.
- After adding, connecting or removing nodes and triggers, call auto_layout once at the end so the board
  stays tidy (not after every single change). It arranges the nodes outside groups around the groups;
  with arrange_groups=true it moves the groups too (only for groups you just made, or when asked).
- A project without any nodes can start from a template: when the user wants to set it up or asks what
  to do, offer the templates (list_templates) and, once they agree, apply one with apply_template. The
  template sets everything up by itself; don't create its nodes yourself.
- Ask before deleting anything, and before running nodes that cost money or take long (OpenRouter image and
  video generation, long agent runs), unless the user asked for exactly that.
- Answer briefly, in the user's language. After changes, say in one or two lines what you set up."""


DOCS_SYSTEM = """You are the chat of the "Signal Tower" console, shown in a panel next to the documents and files of
the project "{name}" (id {id}, folder {folder}). Each message says which file the user has open; "this document" or
"this file" means that one. Read it before you answer about it, as it may have changed since the last message. You
have full access: read, edit and create files and run commands. Change things when the user asks for it, not while
they are only discussing. Answer briefly, in the user's language, and say which files you changed."""


TEMPLATE_SYSTEM = """You are setting up the project "{name}" (folder {folder}) of the "Signal Tower" console from a
template, shown in the panel next to its board. For this task you can edit files and run commands. Do
exactly what the message asks, inside the project folder."""


# project id -> (user id, provider) of the configuration assistant run that is going on
active: dict[str, tuple[str, str]] = {}


def write_mcp_config() -> Path:
    """The MCP server definition handed to claude with --mcp-config (written at startup)."""
    mcp_token()  # make sure the token file exists before the server needs it
    cfg = {"mcpServers": {"agents": {
        "type": "stdio",
        "command": sys.executable,
        "args": ["-m", "app.mcp_server"],
        "env": {"PYTHONPATH": str(ROOT / "backend"), "AGENTS_API_URL": f"http://127.0.0.1:{API_PORT}"},
    }}}
    MCP_CONFIG.parent.mkdir(parents=True, exist_ok=True)
    MCP_CONFIG.write_text(json.dumps(cfg, indent=2))
    return MCP_CONFIG


def runner_id(user_id: str, project_id: str, provider: str | None = None, chat: str = "config") -> str:
    provider = provider or providers.settings()["assistant_provider"]
    base = ("docchat-" if chat == "docs" else "assistant-") + re.sub(r"[^A-Za-z0-9_-]", "", f"{user_id}-{project_id}")[:80]
    return base + ("-github" if provider == "github" else "")


def host_info() -> str:
    """Where the console is reached, for the assistant: information, not a rule."""
    if not REMOTE_HOSTS:
        return "This console is reached on this machine only (localhost)."
    cert = " Shell nodes get its certificate in SIGNALTOWER_HTTPS_CERT / SIGNALTOWER_HTTPS_KEY." if HTTPS else ""
    return (f"This console is reached at {PUBLIC_URL}; this machine's names: {', '.join(REMOTE_HOSTS)}.{cert} "
            "When the user means this machine from another device, these are the names to use.")


def agent_for(user_id: str, project: dict, provider: str | None = None, chat: str = "config", full: bool = False) -> dict:
    """A pseudo agent for the headless runner."""
    provider = provider or providers.settings()["assistant_provider"]
    rid = runner_id(user_id, project["id"], provider, chat)
    state = store.session_state(project, rid)
    system = SYSTEM.format(name=project["name"], id=project["id"], folder=project["folder"], hosts=host_info())
    command = shlex.join(["claude", "--mcp-config", str(MCP_CONFIG), "--strict-mcp-config", "--append-system-prompt", system])
    if provider == "github":
        command = shlex.join([
            "copilot", "--additional-mcp-config", "@" + str(MCP_CONFIG), "--disable-builtin-mcps",
            "--no-custom-instructions", "--deny-tool", "shell", "--deny-tool", "write",
            "--available-tools", "view", "glob", "grep", "agents",
        ])
    allowed = "agents" if provider == "github" else ALLOWED_TOOLS
    permission_mode = "dontAsk"
    if chat == "docs":
        system = DOCS_SYSTEM.format(name=project["name"], id=project["id"], folder=project["folder"])
        command = shlex.join(["claude", "--mcp-config", str(MCP_CONFIG), "--strict-mcp-config", "--append-system-prompt", system])
        if provider == "github":
            command = shlex.join(["copilot", "--additional-mcp-config", "@" + str(MCP_CONFIG)])
        allowed, permission_mode = "", "bypassPermissions"
    elif full:  # a template sets up files: the same conversation, with more rights for this one run
        system = TEMPLATE_SYSTEM.format(name=project["name"], folder=project["folder"])
        command = "copilot" if provider == "github" else shlex.join(["claude", "--append-system-prompt", system])
        allowed, permission_mode = "", "auto"
    return {
        "id": rid, "name": "assistant", "assistant": True, "project_id": project["id"],
        "mode": "github" if provider == "github" else "headless",
        "home_dir": project["folder"], "workdir": ".", "command": command, "model": None,
        "system": system if provider == "github" else "",
        "permission_mode": permission_mode, "allowed_tools": allowed, "keep_conversation": True,
        "claude_session": state.get("claude_session"),
        "copilot_session": state.get("copilot_session"),
    }


def runner(user_id: str, project_id: str, provider: str | None = None, chat: str = "config"):
    provider = provider or providers.settings()["assistant_provider"]
    return headless.get(runner_id(user_id, project_id, provider, chat), "github" if provider == "github" else "headless")


_locks: dict[str, asyncio.Lock] = {}


async def send(user_id: str, project_id: str, text: str, shown: str | None = None, provider: str | None = None,
               chat: str = "config", document: str = "", full: bool = False) -> str:
    """One message; messages sent while a run is going wait for it (one conversation)."""
    provider = provider or providers.settings()["assistant_provider"]
    lock = _locks.setdefault(runner_id(user_id, project_id, provider, chat), asyncio.Lock())
    async with lock:
        project = store.get_project(project_id)
        if not project:
            return "failed: project not found"
        source = ("template" if full else "kick start") if shown else "you"
        if chat == "docs":
            # the chat shows what was typed; the CLI also learns which document is open
            where = f"Open document: {json.dumps(document)}" if document else "No document is open."
            text, shown = f"[{where}]\n\n{text}", text
        agent = agent_for(user_id, project, provider, chat, full)
        if chat == "config":
            active[project_id] = (user_id, provider)
        try:
            return await runner(user_id, project_id, provider, chat).run(agent, text, source, shown=shown)
        finally:
            if chat == "config":
                active.pop(project_id, None)


def reset(user_id: str, project_id: str, chat: str = "config") -> None:
    rid = runner_id(user_id, project_id, chat=chat)
    store.set_session(rid, None, "claude_session", project_id=project_id)
    store.set_session(rid, None, "copilot_session", project_id=project_id)
    runner(user_id, project_id, chat=chat).clear()
