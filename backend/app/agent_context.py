"""What Signal Tower tells an agent about itself, and the board tools for agents marked `configure`.

A live (terminal) agent always learns where it is, in two sentences. One that may configure the
project also gets the "agents" MCP server and the rules for using it, in every mode."""
from . import store

LIVE_MODES = ("terminal", "github_terminal")


def briefing(agent: dict) -> str:
    """"" for runs that need none (a per-prompt agent without `configure`, the console's assistant)."""
    configure = bool(agent.get("configure"))
    if not configure and agent.get("mode") not in LIVE_MODES:
        return ""
    project = store.get_project(agent.get("project_id") or "")
    if not project:
        return ""
    text = (f'You are "{agent.get("name")}", an agent in Signal Tower, a console in which several agents, shell jobs '
            f'and triggers work together. You are part of the project "{project["name"]}".')
    if configure:
        text += (f' You may look at and change its nodes and triggers with the "agents" MCP tools (project id '
                 f'{project["id"]}). Change them only with these tools, never by editing .agentsproject, and ask '
                 "before anything that can't be undone.")
    return text


def instructions(agent: dict) -> str:
    """The briefing, then the agent's own intro (system.md)."""
    return "\n\n".join(x for x in (briefing(agent), (agent.get("system") or "").strip()) if x)


def mcp_args(agent: dict) -> list[str]:
    """CLI arguments that add the board tools to the agent's own MCP servers."""
    if not agent.get("configure"):
        return []
    from .assistant import MCP_CONFIG  # assistant imports the runners that call this

    if agent.get("mode") in ("github", "github_terminal"):
        return ["--additional-mcp-config", f"@{MCP_CONFIG}"]
    return [f"--mcp-config={MCP_CONFIG}"]  # with "=": the flag takes several values otherwise
