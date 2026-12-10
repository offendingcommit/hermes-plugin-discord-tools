"""Settings come from the profile being served, not the shared process environment.

Hermes' own ``agent.secret_scope`` is not installed in CI, so ``_SharedGateway``
stands in for it with the same contract: each profile's values live in a
ContextVar, a miss never falls back to ``os.environ``, and a read with no
profile active raises.
"""

from __future__ import annotations

import json
import os
import re
import sys
import types
import unittest
from contextlib import contextmanager
from contextvars import ContextVar
from unittest import mock

from hermes_plugin_loader import PLUGIN_ROOT, load_plugin_module

plugin = load_plugin_module()
actions = plugin.actions
tools = plugin.tools
hooks = plugin.hooks
profile_scope = sys.modules[plugin.__name__ + ".profile_scope"]

CHANNEL = "222222222222222222"
TRIGGER = "333333333333333333"
STRAY_TOKEN = "stray-process-token"
SESSION = {
    "HERMES_SESSION_PLATFORM": "discord",
    "HERMES_SESSION_CHAT_ID": CHANNEL,
    "HERMES_SESSION_MESSAGE_ID": TRIGGER,
}


class _SharedGateway:
    def __init__(self) -> None:
        self._active: ContextVar[dict[str, str] | None] = ContextVar("active", default=None)
        self.module = types.ModuleType("agent.secret_scope")
        self.module.get_secret = self._get_secret  # type: ignore[attr-defined]

    def _get_secret(self, name: str, default: str | None = None) -> str | None:
        profile = self._active.get()
        if profile is None:
            raise RuntimeError("no profile active")
        return profile.get(name, default)

    @contextmanager
    def serving(self, **profile: str):
        token = self._active.set(profile)
        try:
            yield
        finally:
            self._active.reset(token)


class SharedGatewayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.gateway = _SharedGateway()
        agent = types.ModuleType("agent")
        agent.secret_scope = self.gateway.module  # type: ignore[attr-defined]
        for patch in (
            mock.patch.dict(sys.modules, {"agent": agent, "agent.secret_scope": self.gateway.module}),
            mock.patch.dict(os.environ, {"DISCORD_BOT_TOKEN": STRAY_TOKEN}),
            mock.patch.object(actions, "session_lookup", lambda: lambda name: SESSION.get(name, "")),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_each_persona_reacts_with_its_own_token(self) -> None:
        used: list[str] = []

        def add_reaction(client, channel_id, message_id, emoji):
            used.append(client.token)

        with mock.patch.object(actions.DiscordLiveActions, "add_reaction", add_reaction):
            for token in ("first-token", "second-token"):
                with self.gateway.serving(DISCORD_BOT_TOKEN=token):
                    result = json.loads(actions.discord_react({"emoji": "🔥"}))
                    self.assertTrue(result["success"], result)

        self.assertEqual(used, ["first-token", "second-token"])

    def test_each_persona_reads_with_its_own_token(self) -> None:
        used: list[str] = []

        def read_channel(client, channel_id, **_kwargs):
            used.append(client.token)
            return {"guild_id": "", "channel_id": channel_id, "channel_name": "", "messages": []}

        with mock.patch.object(tools.DiscordLiveFetcher, "read_channel", read_channel):
            with self.gateway.serving(DISCORD_BOT_TOKEN="first-token"):
                tools.discord_read_channel({"channel_id_or_url": CHANNEL})

        self.assertEqual(used, ["first-token"])

    def test_a_persona_without_a_token_never_borrows_the_process_token(self) -> None:
        with self.gateway.serving():
            result = json.loads(actions.discord_react({"emoji": "🔥"}))
        self.assertFalse(result["success"])
        self.assertIn("DISCORD_BOT_TOKEN", result["error"])

    def test_no_active_persona_is_refused(self) -> None:
        with self.assertRaises(RuntimeError):
            profile_scope.profile_env()

    def test_story_hints_come_from_the_persona(self) -> None:
        hints = json.dumps([{"name": "Tea", "keywords": ["tea"], "hint": "h"}])
        with self.gateway.serving(DISCORD_TOOLS_STORY_HINTS=hints):
            result = hooks.inject_discord_read_hint(user_message="more tea?")
        self.assertIn("Tea", result["context"])

    def test_story_threads_come_from_the_persona(self) -> None:
        with self.gateway.serving(DISCORD_TOOLS_STORY_THREAD_ID=CHANNEL):
            threads = tools._load_story_threads(profile_scope.profile_env())
        self.assertEqual([t["thread_id"] for t in threads], [CHANNEL])


class SettingsListTests(unittest.TestCase):
    def test_every_setting_the_code_reads_is_listed(self) -> None:
        read = set()
        for name in ("actions.py", "tools.py", "hooks.py"):
            source = (PLUGIN_ROOT / name).read_text()
            read |= set(re.findall(r"""(?:env\.get\(|_env_int\(env, )"(DISCORD_\w+)\"""", source))
        self.assertEqual(read - set(profile_scope.SETTINGS), set())
        self.assertTrue(read)


if __name__ == "__main__":
    unittest.main()
