"""What beaconry asks of ``correspond``, checked against the installed package.

Skips when correspond is not installed. A dry run, so nothing is sent.
"""

import dataclasses
import inspect

import pytest

from beaconry import channels

correspond = pytest.importorskip("correspond")


def test_send_takes_what_beaconry_passes():
    inspect.signature(correspond.send).bind(
        "ntfy:", "body", title="title", priority="normal"
    )


def test_every_priority_beaconry_uses_is_one_correspond_accepts():
    for priority in set(channels._CORRESPOND_PRIORITY.values()):
        assert priority in correspond.model.PRIORITIES


def test_the_result_says_whether_it_was_sent_and_why_not():
    fields = {f.name for f in dataclasses.fields(correspond.model.SendResult)}
    assert {"ok", "error"} <= fields
