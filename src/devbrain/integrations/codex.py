import json
from collections.abc import Sequence

from devbrain.application.integrations import Launch, ManagedFile
from devbrain.integrations.editing import SERVER, TomlBlock, session_hook_file, skill_files


class Codex:
    name = "codex"
    next_steps = (
        "Codex reads project settings only in a trusted project: start it here and trust the "
        "folder, then review the session hook with /hooks."
    )

    def files(self, launch: Launch, *, skills: bool) -> Sequence[ManagedFile]:
        # A JSON string without ASCII escaping is also a valid TOML string.
        command = json.dumps(launch.command, ensure_ascii=False)
        arguments = json.dumps([*launch.options, "serve"], ensure_ascii=False)
        body = f"[mcp_servers.{SERVER}]\ncommand = {command}\nargs = {arguments}\n"
        return [
            TomlBlock(".codex/config.toml", body),
            session_hook_file(".codex/hooks.json", launch),
            *(skill_files(".agents/skills") if skills else ()),
        ]
