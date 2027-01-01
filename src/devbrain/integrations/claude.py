from collections.abc import Sequence

from devbrain.application.integrations import Launch, ManagedFile
from devbrain.integrations.editing import mcp_servers_file, session_hook_file, skill_files


class ClaudeCode:
    name = "claude"
    next_steps = (
        "Start Claude Code in this project, trust the folder and approve the `devbrain` server. "
        "Check with /mcp and /hooks."
    )

    def files(self, launch: Launch, *, skills: bool) -> Sequence[ManagedFile]:
        server = {
            "type": "stdio",
            "command": launch.command,
            "args": [*launch.options, "serve"],
        }
        return [
            mcp_servers_file(".mcp.json", server),
            session_hook_file(".claude/settings.json", launch),
            *(skill_files(".claude/skills") if skills else ()),
        ]
