"""Remove secrets from anything a notice carries, before it is sent or stored.

:func:`scrub` walks strings, mappings and sequences and replaces what looks like a
secret with ``[REDACTED]``: PEM blocks, common token shapes (GitHub, Anthropic, OpenAI,
Slack, AWS, Google, PyPI, GitLab, JWTs, bearer tokens), credentials in URLs,
``name=value`` pairs whose name sounds secret, long hex strings, and long mixed-case
base64-like runs. Literal values the caller knows to be secret (an ntfy topic, a
password read from a config file) are passed as ``secrets=`` and replaced wherever
they occur. The names in a mapping are read too, but for the field names of a check and
of a notice.

It is a safety net, not a guarantee: a secret with no recognisable shape and not passed
as a literal gets through. The caller who knows a secret should pass it.

>>> scrub("token=abc123 and the rest")
'token=[REDACTED] and the rest'
>>> scrub({"password": "hunter2", "note": "ok"})
{'password': '[REDACTED]', 'note': 'ok'}
>>> scrub(["topic is my-private-topic"], secrets=["my-private-topic"])
['topic is [REDACTED]']
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping
from dataclasses import fields
from typing import Any

from beaconry.model import Check, Notice

REDACTED = "[REDACTED]"

#: The names a recorded notice is read back by: they stay, even when a secret is spelled so.
_FIELD_NAMES = frozenset(
    {f.name for record in (Check, Notice) for f in fields(record)}
    | {"silence", "ok", "channel", "error"}  # of a silenced check, and of a delivery
)

#: Words that make a name secret, matched as a whole segment of the name (split on
#: ``_``, ``-``, ``.``), so ``DB_PASSWORD`` and ``SHARED_PW_X`` are secret names and
#: ``tokenizer`` or ``passed`` are not.
_SECRET_WORD = (
    r"(?:password|passwd|passphrase|pw|pwd|secrets?|token|api[_-]?key|apikey"
    r"|private[_-]?key|access[_-]?key|credentials?|authorization|cookie|session[_-]?id"
    r"|topic|signing[_-]?key)"
)
_NAME = rf"(?:[A-Za-z0-9]+[_.-])*{_SECRET_WORD}(?:[_.-][A-Za-z0-9]+)*"
#: A mapping key that names a secret: identifier-shaped only (``API_KEY``, ``password``),
#: so a key that is a unit or file name (``token-refresh.service``) is scrubbed as text.
_SECRET_KEY = re.compile(rf"(?i)(?:[A-Za-z0-9]+_)*{_SECRET_WORD}(?:_[A-Za-z0-9]+)*")
_KV = re.compile(
    rf"(?i)(?<![\w.-])({_NAME})(?![\w.-])([\"']?\s*([=:])\s*)"
    r"(\"[^\"\n]*\"|'[^'\n]*'|(?:\[REDACTED\]|[^\s\"',;)\]}])+)"
)
_PLAIN_WORD = re.compile(r"[A-Za-z]+")


def _kv_sub(m: re.Match) -> str:
    """Redact the value of a secret-named pair, except a plain word after ``:`` (prose)."""
    name, sep, op, value = m.group(1), m.group(2), m.group(3), m.group(4)
    if op == ":" and _PLAIN_WORD.fullmatch(value):
        return m.group(0)  # "Deploy token: expires in 3d", "(topic: storage)"
    quote = value[0] if value[:1] in "\"'" and len(value) > 1 else ""
    return f"{name}{sep}{quote}{REDACTED}{quote}"


_HEX = re.compile(r"\b[0-9a-fA-F]{32,}\b")
#: A 40-hex git commit id is kept where the text says it is one.
_COMMIT_CONTEXT = re.compile(
    r"(?i)(?:commit|sha|rev|revision|head|deploy(?:ed)?|@)\W{0,3}$"
)


def _hex_sub(m: re.Match) -> str:
    before = m.string[max(0, m.start() - 12) : m.start()]
    if len(m.group()) == 40 and _COMMIT_CONTEXT.search(before):
        return m.group()
    return REDACTED


_PATTERNS: tuple[tuple[re.Pattern, object], ...] = (
    # PEM blocks (private keys, certificates)
    (
        re.compile(r"-----BEGIN [A-Z0-9 ]+-----.*?-----END [A-Z0-9 ]+-----", re.DOTALL),
        REDACTED,
    ),
    # credentials inside a URL: scheme://user:pass@host
    (re.compile(r"(?<=://)[^/\s:@]+:[^/\s@]+(?=@)"), REDACTED),
    # bearer / basic authorization values
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"), rf"\1 {REDACTED}"),
    # well-known token shapes
    (
        re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"),
        REDACTED,
    ),
    (re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{16,}"), REDACTED),
    (re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}"), REDACTED),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), REDACTED),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"), REDACTED),
    (re.compile(r"\bhf_[A-Za-z0-9]{20,}"), REDACTED),
    (re.compile(r"\bpypi-[A-Za-z0-9_-]{16,}"), REDACTED),
    (re.compile(r"\bglpat-[A-Za-z0-9_-]{16,}"), REDACTED),
    (
        re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
        REDACTED,
    ),
    # name=value / name: value where the name sounds secret
    (_KV, _kv_sub),
    # long hex (hashes, keys), except a git commit id said to be one
    (_HEX, _hex_sub),
)

#: A long run of base64-ish characters: redacted only when it mixes digits and both
#: cases and is not path-like, so identifiers and file paths survive.
_LONG_RUN = re.compile(r"[A-Za-z0-9+/_=-]{32,}")


def _looks_random(s: str) -> bool:
    return (
        s.count("/") <= 2
        and any(ch.isdigit() for ch in s)
        and any(ch.islower() for ch in s)
        and any(ch.isupper() for ch in s)
    )


def scrub_text(text: str, *, secrets: Iterable[str] = ()) -> str:
    """``text`` with secret-looking substrings and the literal ``secrets`` redacted.

    >>> scrub_text("ghp_" + "a1B2" * 6)
    '[REDACTED]'
    >>> scrub_text("see https://bob:pw@example.org/x")
    'see https://[REDACTED]@example.org/x'
    >>> scrub_text("sha 0123456789abcdef0123456789abcdef01")
    'sha [REDACTED]'
    >>> scrub_text('{"password": "hunter2"}')
    '{"password": "[REDACTED]"}'
    >>> scrub_text('password="my secret pass" next')
    'password="[REDACTED]" next'
    >>> scrub_text("tests passed: 12/12; tokenizer: broken; Deploy token: expires in 3d")
    'tests passed: 12/12; tokenizer: broken; Deploy token: expires in 3d'
    >>> scrub_text("deployed 0123456789abcdef0123456789abcdef01234567")
    'deployed 0123456789abcdef0123456789abcdef01234567'
    >>> scrub_text("token=ghp_" + "a1B2" * 6)
    'token=[REDACTED]'
    >>> scrub_text("short sha 5d044a9 stays")
    'short sha 5d044a9 stays'
    >>> scrub_text("/usr/lib/python3.12/site-packages/some_long_module_name/x.py")
    '/usr/lib/python3.12/site-packages/some_long_module_name/x.py'
    >>> scrub_text("key Zx81kQp0LmN3vB7tR2yW9sD4fG6hJ1aE")
    'key [REDACTED]'
    """
    for s in sorted({s for s in secrets if s}, key=len, reverse=True):
        text = text.replace(s, REDACTED)
    for pattern, repl in _PATTERNS:
        text = pattern.sub(repl, text)
    return _LONG_RUN.sub(
        lambda m: REDACTED if _looks_random(m.group()) else m.group(), text
    )


def scrub(obj: Any, *, secrets: Iterable[str] = ()) -> Any:
    """A copy of ``obj`` (str, mapping, list/tuple, or scalar) with secrets redacted.

    A mapping value whose key sounds secret (``password``, ``api_key``, ``NTFY_TOPIC``)
    is redacted whole. A key is scrubbed as text: two that then read the same are numbered,
    so no value is lost. Other scalars are returned as they are.

    >>> scrub({"env": {"API_KEY": 12345}, "n": 3, "lines": ("ok", "Bearer abcdefghij")})
    {'env': {'API_KEY': '[REDACTED]'}, 'n': 3, 'lines': ['ok', 'Bearer [REDACTED]']}
    >>> scrub({"q-red": 1, "q-blue": 2, "ok": 3}, secrets=["red", "blue", "ok"])
    {'q-[REDACTED]': 1, 'q-[REDACTED] (2)': 2, 'ok': 3}
    """
    secrets = tuple(secrets)

    def walk(o):
        if isinstance(o, str):
            return scrub_text(o, secrets=secrets)
        if isinstance(o, Mapping):
            values = (REDACTED if _is_secret_key(k, v) else walk(v) for k, v in o.items())
            return dict(zip(_scrubbed_keys(o, secrets), values))
        if isinstance(o, (list, tuple)):
            return [walk(v) for v in o]
        return o

    return walk(obj)


def _scrubbed_keys(keys: Collection[Any], secrets: Iterable[str]) -> list[Any]:
    """``keys`` in their order, scrubbed, each still different from all the others."""
    taken, used, out = set(keys), {}, []
    for key in keys:
        if isinstance(key, str) and key not in _FIELD_NAMES:
            shown = scrub_text(key, secrets=secrets)
            if shown != key:
                key, n = shown, used.get(shown, 1)
                while key in taken:
                    n += 1
                    key = f"{shown} ({n})"
                taken.add(key)
                used[shown] = n
        out.append(key)
    return out


def _is_secret_key(key, value) -> bool:
    return (
        isinstance(key, str)
        and _SECRET_KEY.fullmatch(key) is not None
        and not isinstance(value, (Mapping, list, tuple, bool))
        and value not in (None, "")
    )
