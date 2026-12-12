"""default_sender: always notices; an old $NTFY_TOPIC keeps the text visible, $NTFY_URL keeps a self-hosted server (#7)."""

import pytest

from beaconry import channels


def _spy(monkeypatch):
    seen = []

    def fake(**kw):
        seen.append(kw)
        return lambda notice: (True, "")

    monkeypatch.setattr(channels, "notices_sender", fake)
    return seen


def test_it_delivers_through_notices_and_keeps_an_old_topic_visible(monkeypatch):
    seen = _spy(monkeypatch)
    monkeypatch.delenv("NTFY_URL", raising=False)
    monkeypatch.setenv("NTFY_TOPIC", "old-topic")
    channels.default_sender()
    monkeypatch.delenv("NTFY_TOPIC")
    channels.default_sender()
    assert seen == [{"reveal": True}, {"reveal": False}]


def test_a_self_hosted_ntfy_server_goes_through_notices_as_a_private_channel(monkeypatch):
    seen = _spy(monkeypatch)
    monkeypatch.setenv("NTFY_URL", "https://ntfy.example.org")
    monkeypatch.setenv("NTFY_TOPIC", "t")
    channels.default_sender()
    (kw,) = seen
    assert kw["reveal"] is True
    assert kw["settings"] == {
        "default": ["ntfy"],
        "channels": {
            "ntfy": {
                "plugin": "ntfy",
                "server": "https://ntfy.example.org",
                "exposure": "private",
            }
        },
    }


def test_the_self_hosted_settings_are_valid_notices_settings(monkeypatch):
    config = pytest.importorskip("notices.config")
    seen = _spy(monkeypatch)
    monkeypatch.setenv("NTFY_URL", "https://ntfy.example.org")
    channels.default_sender()
    assert (
        config.load(seen[0]["settings"])["channels"]["ntfy"]["server"]
        == "https://ntfy.example.org"
    )


def test_tick_with_no_send_uses_the_default(monkeypatch):
    from beaconry import monitor

    chosen = []
    monkeypatch.setattr(
        channels, "default_sender", lambda: chosen.append(1) or (lambda n: (True, ""))
    )
    send, _gather, _scrub = monitor._defaults(None, None, None)
    assert chosen == [1] and callable(send)


def test_with_the_real_notices_the_default_is_the_notices_sender(monkeypatch):
    monkeypatch.delenv("NTFY_URL", raising=False)
    assert channels.default_sender().channel == "notices"
