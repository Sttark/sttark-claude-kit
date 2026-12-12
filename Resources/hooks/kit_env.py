"""Shared by every Kit hook and script that starts `claude` (no hook entry of its own). The app copies it next to them.
Plain functions, Python 3.9, no third-party imports, nothing runs when it loads.

The Kit uses the Claude Code sign-in (the company Max plan). A key in the environment would send the call to the API and
bill it there, so no call gets ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN.

clean_env(env=None, drop_prefixes=()): a copy of env (os.environ when it is None) without those two variables, with
whatever value they have (an empty one too), and without any variable whose name starts with a word of drop_prefixes.
Every other variable stays (ANTHROPIC_BASE_URL and the rest). env itself is not changed.
SESSION_PREFIXES: the variables of the session a hook runs in; a side call drops them so it is a plain call.

Use it for every `claude` call: subprocess.run([...claude...], env=kit_env.clean_env(...)). tools/kit-env-test.py
checks each caller and fails for a hook that starts `claude -p` without it.
"""
import os

NO_KEYS = ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN')
SESSION_PREFIXES = ('CLAUDE_CODE_', 'CLAUDECODE', 'CLAUDE_PID', 'CLAUDE_EFFORT')


def clean_env(env=None, drop_prefixes=()):
    src = os.environ if env is None else env
    prefixes = tuple(drop_prefixes)
    return {k: v for k, v in src.items() if k not in NO_KEYS and not (prefixes and k.startswith(prefixes))}
