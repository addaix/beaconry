"""default_sender: notices when it imports (a topic in $NTFY_TOPIC still shows the text), else the stdlib ntfy POST (#7)."""

import sys

import pytest

from beaconry import channels


def _spy(monkeypatch):
    seen = []

    def fake(**kw):
        seen.append(kw)
        return lambda notice: (True, "")

    monkeypatch.setattr(channels, "notices_sender", fake)
    return seen


def test_without_notices_the_plain_ntfy_sender_is_used(monkeypatch):
    monkeypatch.setitem(sys.modules, "notices", None)  # an import of it fails
    send = channels.default_sender()
    assert getattr(send, "channel", None) != "notices"
    monkeypatch.delenv("NTFY_TOPIC", raising=False)
    assert send(channels.Notice(title="t", body="b"))[0] is False  # ntfy_sender: no topic


def test_with_notices_it_delivers_through_notices_and_keeps_an_old_topic_visible(monkeypatch):
    monkeypatch.setitem(sys.modules, "notices", sys)  # anything importable
    seen = _spy(monkeypatch)
    monkeypatch.setenv("NTFY_TOPIC", "old-topic")
    channels.default_sender()
    monkeypatch.delenv("NTFY_TOPIC")
    channels.default_sender()
    assert seen == [{"reveal": True}, {"reveal": False}]


def test_a_self_hosted_ntfy_server_keeps_the_plain_sender(monkeypatch):
    monkeypatch.setitem(sys.modules, "notices", sys)
    seen = _spy(monkeypatch)
    monkeypatch.setenv("NTFY_URL", "https://ntfy.example.org")
    monkeypatch.setenv("NTFY_TOPIC", "t")
    posted = []
    monkeypatch.setattr(
        channels.urllib.request, "urlopen",
        lambda req, timeout=None: posted.append(req.full_url) or type("R", (), {"read": lambda s: b"", "__enter__": lambda s: s, "__exit__": lambda s, *a: None})(),
    )
    ok, _ = channels.default_sender()(channels.Notice(title="t", body="b"))
    assert seen == [] and ok and posted == ["https://ntfy.example.org/t"]


def test_tick_with_no_send_uses_the_default(monkeypatch):
    from beaconry import monitor

    chosen = []
    monkeypatch.setattr(channels, "default_sender", lambda: chosen.append(1) or (lambda n: (True, "")))
    send, _gather, _scrub = monitor._defaults(None, None, None)
    assert chosen == [1] and callable(send)


@pytest.mark.skipif(sys.version_info < (3, 11), reason="notices needs Python 3.11+")
def test_with_the_real_notices_the_default_is_the_notices_sender(monkeypatch):
    pytest.importorskip("notices")
    assert channels.default_sender().channel == "notices"
