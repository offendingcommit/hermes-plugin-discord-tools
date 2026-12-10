"""Read this plugin's settings from the Hermes profile being served."""

from __future__ import annotations

import importlib
import os

SETTINGS = (
    "DISCORD_BOT_TOKEN",
    "DISCORD_TOKEN",
    "DISCORD_TOOLS_ALLOWED_GUILDS",
    "DISCORD_TOOLS_MAX_CHARS",
    "DISCORD_TOOLS_MAX_MESSAGES",
    "DISCORD_TOOLS_STORY_HINTS",
    "DISCORD_TOOLS_STORY_HINTS_JSON",
    "DISCORD_TOOLS_STORY_THREADS",
    "DISCORD_TOOLS_STORY_THREADS_JSON",
    "DISCORD_TOOLS_STORY_THREAD_ID",
    "DISCORD_TOOLS_TIMEOUT_SECONDS",
)


def _hermes_secret_scope():
    try:
        return importlib.import_module("agent.secret_scope")
    except ModuleNotFoundError as exc:
        if exc.name not in {"agent", "agent.secret_scope"}:
            raise
        return None


def profile_env() -> dict[str, str]:
    """The settings that are set for the current profile.

    In a gateway that serves several profiles these are not in ``os.environ``,
    and Hermes raises rather than guess when no profile is active.
    """
    scope = _hermes_secret_scope()
    read = scope.get_secret if scope is not None else os.environ.get
    values = {name: read(name) for name in SETTINGS}
    return {name: value for name, value in values.items() if value is not None}
