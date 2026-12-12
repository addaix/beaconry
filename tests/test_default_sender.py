"""default_sender: always notices; an old $NTFY_TOPIC keeps the text visible, $NTFY_URL keeps a self-hosted server (#7)."""

import json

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
    from notices import config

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


def _post_to_ntfy(monkeypatch, seen, home):
    from notices.channels import ntfy

    def http(method, url, *, data=None, headers=None, **kw):
        seen.append((method, url, json.loads(data)))
        return 200, b"{}"

    monkeypatch.setattr(ntfy, "http", http)
    monkeypatch.setenv("NOTICES_ALLOW_UNDER_TEST", "1")  # this test fakes the transport
    monkeypatch.setenv(
        "NOTICES_HOME", "/nonexistent-notices-home"
    )  # no user settings file
    return channels.Notice(source="box", title="box: 1 issue(s)", body="Disk / 91% used")


def test_an_old_topic_still_shows_the_full_text_on_the_public_relay(monkeypatch, tmp_path):
    seen = []
    notice = _post_to_ntfy(monkeypatch, seen, tmp_path)
    monkeypatch.delenv("NTFY_URL", raising=False)
    monkeypatch.setenv("NTFY_TOPIC", "old-topic")
    assert channels.default_sender()(notice) == (True, "")
    (_, url, body), *_ = seen
    assert url.startswith("https://ntfy.sh") and body["topic"] == "old-topic"
    assert body["title"] == "box: 1 issue(s)" and body["message"] == "Disk / 91% used"


def test_a_self_hosted_server_gets_the_full_text_at_its_own_url(monkeypatch, tmp_path):
    seen = []
    notice = _post_to_ntfy(monkeypatch, seen, tmp_path)
    monkeypatch.setenv("NTFY_URL", "https://ntfy.example.org")
    monkeypatch.setenv("NTFY_TOPIC", "t")
    assert channels.default_sender()(notice) == (True, "")
    (_, url, body), *_ = seen
    assert url.startswith("https://ntfy.example.org") and body["topic"] == "t"
    assert body["title"] == "box: 1 issue(s)" and body["message"] == "Disk / 91% used"
