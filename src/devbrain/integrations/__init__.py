"""Adapters for coding agents. Everything specific to one agent stays in its module."""

from collections.abc import Mapping

from devbrain.application.integrations import AgentIntegration
from devbrain.integrations.claude import ClaudeCode
from devbrain.integrations.codex import Codex
from devbrain.integrations.cursor import Cursor

INTEGRATIONS: Mapping[str, AgentIntegration] = {
    integration.name: integration for integration in (ClaudeCode(), Codex(), Cursor())
}
