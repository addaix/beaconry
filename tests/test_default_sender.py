"""default_sender: always notices. Settings are decided once (the notices file, else the default
ntfy channel); $NTFY_TOPIC and $NTFY_URL fill in what a ntfy channel leaves out; $NTFY_TOPIC
reveals the text only when there is no settings file (#7, #18)."""

import json
import socket
from unittest import mock

import pytest

from beaconry import channels


LOOPBACK = ("127.0.0.1", "::1", "localhost")


@pytest.fixture(autouse=True)
def no_real_post(monkeypatch):
    """No test reaches a real server of any channel: a test that fakes its transport replaces this.

    Both layers raise ``pytest.fail`` (a plain exception would be caught by notices and become
    a failed receipt, which a test asserting ``not ok`` would accept): ntfy's transport, and any
    non-loopback socket connection, whatever the channel. ``no_network`` stays inside as a net
    for subprocesses.
    """
    from notices.channels import ntfy
    from notices.testing import no_network

    real_connect = socket.socket.connect

    def guarded(self, address):
        if (address[0] if isinstance(address, tuple) else address) not in LOOPBACK:
            pytest.fail(f"a test tried to reach the network: {address!r}", pytrace=False)
        return real_connect(self, address)


    def refuse(method, url, **kw):
        pytest.fail(f"a test tried a real {method} to {url}", pytrace=False)

    monkeypatch.setattr(ntfy, "http", refuse)
    # patched inside no_network, so this guard is the outer one and its failure is not caught
    with no_network(), mock.patch.object(socket.socket, "connect", guarded):
        yield


@pytest.fixture(autouse=True)
def notices_home(monkeypatch, tmp_path):
    """Each test sees its own notices home: no user settings file unless it writes one."""
    home = tmp_path / "notices-home"
    home.mkdir()
    monkeypatch.setenv("NOTICES_HOME", str(home))
    return home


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
    assert seen == [{"reveal": True, "settings": {}}, {"reveal": False, "settings": {}}]


def test_a_self_hosted_ntfy_server_goes_through_notices_as_a_private_channel(monkeypatch):
    seen = _spy(monkeypatch)
    monkeypatch.setenv("NTFY_URL", "https://ntfy.example.org")
    monkeypatch.setenv("NTFY_TOPIC", "t")
    channels.default_sender()
    (kw,) = seen
    assert kw["reveal"] is True
    assert kw["settings"] == {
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
    monkeypatch.setenv("NOTICES_HOME", str(home))  # no user settings file unless written
    return channels.Notice(source="box", title="box: 1 issue(s)", body="Disk / 91% used")


def test_an_old_topic_still_shows_the_full_text_on_the_public_relay(monkeypatch, notices_home):
    seen = []
    notice = _post_to_ntfy(monkeypatch, seen, notices_home)
    monkeypatch.delenv("NTFY_URL", raising=False)
    monkeypatch.setenv("NTFY_TOPIC", "old-topic")
    assert channels.default_sender()(notice) == (True, "")
    (_, url, body), *_ = seen
    assert url.startswith("https://ntfy.sh") and body["topic"] == "old-topic"
    assert body["title"] == "box: 1 issue(s)" and body["message"] == "Disk / 91% used"


def test_a_self_hosted_server_gets_the_full_text_at_its_own_url(monkeypatch, notices_home):
    seen = []
    notice = _post_to_ntfy(monkeypatch, seen, notices_home)
    monkeypatch.setenv("NTFY_URL", "https://ntfy.example.org")
    monkeypatch.setenv("NTFY_TOPIC", "t")
    assert channels.default_sender()(notice) == (True, "")
    (_, url, body), *_ = seen
    assert url.startswith("https://ntfy.example.org") and body["topic"] == "t"
    assert body["title"] == "box: 1 issue(s)" and body["message"] == "Disk / 91% used"


def _settings_file(home, text):
    (home / "config.toml").write_text(text)


_PHONE = """default = ["phone"]
[channels.phone]
plugin = "ntfy"
topic = "file-topic"
"""


def test_a_settings_file_decides_and_an_env_topic_does_not_reveal(monkeypatch, notices_home):
    seen = _spy(monkeypatch)
    _settings_file(notices_home, _PHONE)
    monkeypatch.setenv("NTFY_TOPIC", "env-topic")
    monkeypatch.setenv("NTFY_URL", "https://ntfy.sh")
    channels.default_sender()
    channels.default_sender(reveal=True)
    assert [kw["reveal"] for kw in seen] == [False, True]
    phone = seen[0]["settings"]["channels"]["phone"]
    assert phone["topic"] == "file-topic" and phone["server"] == "https://ntfy.sh"


def test_reveal_overrides_the_old_topic_without_a_settings_file(monkeypatch):
    seen = _spy(monkeypatch)
    monkeypatch.delenv("NTFY_URL", raising=False)
    monkeypatch.setenv("NTFY_TOPIC", "old-topic")
    channels.default_sender(reveal=False)
    assert seen == [{"reveal": False, "settings": {}}]


def test_an_env_topic_does_not_reveal_the_text_on_a_settings_file_relay(
    monkeypatch, notices_home
):
    """The env var names one topic; the file sends elsewhere: keep the text off it."""
    seen = []
    notice = _post_to_ntfy(monkeypatch, seen, notices_home)
    _settings_file(notices_home, _PHONE)
    monkeypatch.setenv("NTFY_TOPIC", "env-topic")
    monkeypatch.delenv("NTFY_URL", raising=False)
    assert channels.default_sender()(notice) == (True, "")
    (_, url, body), *_ = seen
    assert url.startswith("https://ntfy.sh") and body["topic"] == "file-topic"
    assert "Disk" not in json.dumps(body) and "1 issue" not in json.dumps(body)


def test_an_unusable_settings_file_still_scrubs_the_env_topic(monkeypatch, notices_home):
    _settings_file(notices_home, "default = [\n")
    monkeypatch.setenv("NTFY_TOPIC", "env-topic")
    monkeypatch.delenv("NTFY_URL", raising=False)
    monkeypatch.setenv("NTFY_URL", "https://ntfy.self.example")  # must not crash the tick
    send = channels.default_sender()
    assert send.secrets() == ("env-topic",)
    ok, detail = send(channels.Notice(source="box", title="t", body="b"))
    assert not ok and "config.toml" in detail and "Error" in detail


@pytest.mark.parametrize("text", ["", "[demote]\n", '[inbox]\ntopic = "in"\n'])
def test_a_self_hosted_server_is_kept_when_a_settings_file_names_no_server(
    monkeypatch, notices_home, text
):
    """A file that leaves the ntfy server out must not send a private topic to ntfy.sh."""
    seen = []
    notice = _post_to_ntfy(monkeypatch, seen, notices_home)
    _settings_file(notices_home, text)
    monkeypatch.setenv("NTFY_URL", "https://ntfy.self.example")
    monkeypatch.setenv("NTFY_TOPIC", "my-private-topic")
    assert channels.default_sender()(notice) == (True, "")
    (_, url, body), *_ = seen
    assert url.startswith("https://ntfy.self.example")
    assert body["topic"] == "my-private-topic" and body["title"] == "box: 1 issue(s)"


def test_a_server_the_file_names_is_kept_over_ntfy_url(monkeypatch, notices_home):
    seen = _spy(monkeypatch)
    _settings_file(
        notices_home,
        '[channels.ntfy]\nplugin = "ntfy"\nserver = "https://mine.example"\n',
    )
    monkeypatch.setenv("NTFY_URL", "https://other.example")
    channels.default_sender()
    assert seen[0]["settings"]["channels"]["ntfy"]["server"] == "https://mine.example"


def test_settings_are_decided_once_a_file_written_later_is_not_read(
    monkeypatch, notices_home
):
    """No file when the sender is made: a file that appears later must not get the text."""
    seen = []
    notice = _post_to_ntfy(monkeypatch, seen, notices_home)
    monkeypatch.delenv("NTFY_URL", raising=False)
    monkeypatch.setenv("NTFY_TOPIC", "env-topic")
    send = channels.default_sender()
    _settings_file(notices_home, _PHONE)
    assert send(notice) == (True, "")
    (_, _url, body), *_ = seen
    assert body["topic"] == "env-topic"


@pytest.mark.parametrize(
    "url",
    [
        "https://ntfy.sh",
        "https://ntfy.sh/",
        "HTTP://NTFY.SH",
        "https://ntfy.sh:443",
        "https://ntfy.sh.",
        "https://ntfy.sh?",
        "https://ntfy.sh/#",
        "https://www.ntfy.sh",
        " https://ntfy.sh ",
        # spellings urllib and the socket layer read as ntfy.sh
        "https://ntfy%2Esh",
        "https://ntfy\u200b.sh",
        "https://nt\u00adfy.sh",
        "https://\uff4e\uff54\uff46\uff59.sh",
        "https://ntfy\u3002sh",
        "https://me@ntfy.sh",
        "http://ntfy.sh\\@own.example",
    ],
)
def test_ntfy_url_naming_the_public_relay_does_not_make_a_file_channel_private(
    monkeypatch, notices_home, url
):
    seen = []
    notice = _post_to_ntfy(monkeypatch, seen, notices_home)
    _settings_file(notices_home, _PHONE)
    monkeypatch.setenv("NTFY_URL", url)
    monkeypatch.setenv("NTFY_TOPIC", "env-topic")
    assert channels.default_sender()(notice) == (True, "")
    (_, _url, body), *_ = seen
    assert body["topic"] == "file-topic"
    assert "Disk" not in json.dumps(body) and "1 issue" not in json.dumps(body)


@pytest.mark.parametrize("url", ["<https://ntfy.sh>", "URL:https://ntfy.sh"])
def test_an_ntfy_url_that_is_no_address_sends_nothing_and_says_so(
    monkeypatch, notices_home, url
):
    seen = []
    notice = _post_to_ntfy(monkeypatch, seen, notices_home)
    _settings_file(notices_home, _PHONE)
    monkeypatch.setenv("NTFY_URL", url)
    monkeypatch.setenv("NTFY_TOPIC", "env-topic")
    sent, detail = channels.default_sender()(notice)
    assert not sent and "$NTFY_URL" in detail and seen == []


def test_a_channel_s_own_exposure_wins_over_the_filled_in_private(monkeypatch, notices_home):
    seen = _spy(monkeypatch)
    _settings_file(notices_home, _PHONE + 'exposure = "public"\n')
    monkeypatch.setenv("NTFY_URL", "https://ntfy.self.example")
    channels.default_sender()
    phone = seen[0]["settings"]["channels"]["phone"]
    assert phone["exposure"] == "public" and phone["server"] == "https://ntfy.self.example"


def test_a_channel_that_is_not_a_table_fails_at_send_not_when_made(monkeypatch, notices_home):
    _settings_file(notices_home, '[channels]\nphone = "ntfy"\n')
    monkeypatch.setenv("NTFY_URL", "https://ntfy.self.example")
    send = channels.default_sender()  # no exception here: the tick goes on
    assert callable(send)


def test_a_settings_folder_that_cannot_be_read_fails_the_send_not_the_tick(
    monkeypatch, notices_home
):
    from beaconry import monitor

    _settings_file(notices_home, _PHONE)
    real_stat = channels.os.stat
    target = str(notices_home / "config.toml")

    def denied(path, *args, **kwargs):  # a folder on the path that root could still read
        if str(path) == target:
            raise PermissionError(13, "Permission denied", target)
        return real_stat(path, *args, **kwargs)

    monkeypatch.setattr(channels.os, "stat", denied)
    monkeypatch.setenv("NTFY_TOPIC", "env-topic")
    send, _gather, _scrub = monitor._defaults(None, None, None)
    ok, detail = send(channels.Notice(source="box", title="t", body="b"))
    assert not ok and "PermissionError" in detail and "env-topic" in send.secrets()
    assert str(notices_home) not in detail and "NOTICES_HOME" in detail


@pytest.mark.parametrize("make", ["dangling link", "folder"])
def test_a_settings_name_that_is_not_a_readable_file_fails_the_send(
    monkeypatch, notices_home, make
):
    target = notices_home / "config.toml"
    if make == "folder":
        target.mkdir(parents=True)
    else:
        notices_home.mkdir(parents=True, exist_ok=True)
        target.symlink_to(notices_home / "not-mounted" / "config.toml")
    monkeypatch.setenv("NTFY_TOPIC", "env-topic")
    ok, detail = channels.default_sender()(channels.Notice(source="box", title="t", body="b"))
    assert not ok and "NOTICES_HOME" in detail and str(notices_home) not in detail


@pytest.mark.parametrize("make", ["home on a missing folder", "a folder above", "home is a file"])
def test_a_settings_folder_that_is_meant_to_be_there_fails_the_send(
    monkeypatch, tmp_path, make
):
    gone = tmp_path / "not-mounted"
    if make == "home on a missing folder":
        home = tmp_path / "notices"
        home.symlink_to(gone)
    elif make == "a folder above":
        (tmp_path / "sync").symlink_to(gone)
        home = tmp_path / "sync" / "notices"
    else:
        home = tmp_path / "config.toml"
        home.write_text("")
    monkeypatch.setenv("NOTICES_HOME", str(home))
    monkeypatch.setenv("NTFY_TOPIC", "env-topic")
    ok, detail = channels.default_sender()(channels.Notice(source="box", title="t", body="b"))
    assert not ok and "NOTICES_HOME" in detail and str(tmp_path) not in detail


def test_a_fresh_install_has_no_file(monkeypatch, tmp_path):
    monkeypatch.delenv("NOTICES_HOME")
    monkeypatch.setenv("HOME", str(tmp_path / "empty-home"))
    (tmp_path / "empty-home").mkdir()
    assert channels._notices_settings_file() is None


def test_a_relative_notices_home_fails_the_send(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "notices").mkdir()
    (tmp_path / "notices" / "config.toml").write_text("")  # another folder's file, not read
    monkeypatch.setenv("NOTICES_HOME", "notices")
    monkeypatch.setenv("NTFY_TOPIC", "env-topic")
    ok, detail = channels.default_sender()(channels.Notice(source="box", title="t", body="b"))
    assert not ok and "$NOTICES_HOME" in detail


def test_without_notices_home_the_detail_names_the_default_folder(monkeypatch, tmp_path):
    monkeypatch.delenv("NOTICES_HOME")
    monkeypatch.setenv("HOME", str(tmp_path / "h"))
    (tmp_path / "h").mkdir()
    (tmp_path / "h" / ".local").symlink_to(tmp_path / "gone")
    monkeypatch.setenv("NTFY_TOPIC", "env-topic")
    ok, detail = channels.default_sender()(channels.Notice(source="box", title="t", body="b"))
    assert not ok and "~/.local/share/notices" in detail and "$NOTICES_HOME" not in detail
    assert str(tmp_path) not in detail


def test_when_notices_cannot_name_its_settings_file_the_send_fails(monkeypatch, notices_home):
    from notices import config

    def broken():
        raise RuntimeError("no home")

    monkeypatch.setattr(config, "config_path", broken)
    monkeypatch.setenv("NTFY_TOPIC", "env-topic")
    ok, detail = channels.default_sender()(channels.Notice(source="box", title="t", body="b"))
    assert not ok and "RuntimeError" in detail and "no home" in detail


def test_a_file_that_loads_but_cannot_make_a_notifier_still_scrubs_the_env_topic(
    monkeypatch, notices_home
):
    _settings_file(notices_home, '[demote]\nafter = "abc"\n')
    monkeypatch.setenv("NTFY_TOPIC", "env-topic")
    monkeypatch.delenv("NTFY_URL", raising=False)
    send = channels.default_sender()
    assert send.secrets() == ("env-topic",)
    ok, _detail = send(channels.Notice(source="box", title="t", body="b"))
    assert not ok


def test_an_unusable_file_is_named_without_its_folder(monkeypatch, notices_home):
    _settings_file(notices_home, "default = [\n")
    ok, detail = channels.default_sender()(channels.Notice(source="box", title="t", body="b"))
    assert not ok and "config.toml" in detail and str(notices_home) not in detail


def test_public_relay_detection():
    public = ["ntfy.sh", "https://ntfy.sh:8443/x", "https://a.ntfy.sh", "http://[::1"]
    public += ["<https://ntfy.sh>", "URL:https://ntfy.sh"]
    public += ["https://", "https://[::1", "https://a..b", "http://me@own.example"]
    public += ["http://own.example?@ntfy.sh/", "http://ntfy.sh\\@own.example"]
    public += ["http://2001:db8::1:80", "http://own.example:443.ntfy.sh/", "http://own.example:80a", "http://[::1]:443.ntfy.sh/"]
    own = [
        "https://ntfy.example.org",
        "https://notntfy.sh",
        "https://ntfy.sh.example.org",
        "http://192.168.1.5:8080",
        "http://[fd00::1]:80",
        "http://own.example:8080/path@x",
        "http://ntfy_server:80",
        "https://b\u00fccher.example",
    ]
    assert all(channels._is_public_ntfy(u) for u in public)
    assert not any(channels._is_public_ntfy(u) for u in own)


def test_the_guard_fails_the_test_on_any_outside_connection():
    with pytest.raises(pytest.fail.Exception, match="reach the network"):
        socket.socket().connect(("203.0.113.1", 80))

def test_the_reply_inbox_follows_ntfy_url_unless_it_names_its_own_server(monkeypatch, notices_home):
    seen = _spy(monkeypatch)
    monkeypatch.setenv("NTFY_URL", "https://ntfy.example.org")
    _settings_file(notices_home, _PHONE + '[inbox]\ntopic = "in"\n')
    channels.default_sender()
    _settings_file(notices_home, _PHONE + '[inbox]\ntopic = "in"\nserver = "https://mine.example"\n')
    channels.default_sender()
    _settings_file(notices_home, _PHONE)
    channels.default_sender()
    first, second, third = (kw["settings"] for kw in seen)
    assert first["inbox"] == {"topic": "in", "server": "https://ntfy.example.org"}
    assert second["inbox"] == {"topic": "in", "server": "https://mine.example"}
    assert third["inbox"] == {}  # no inbox set: none is made up
