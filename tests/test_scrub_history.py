"""Scrubbing secrets, and the history store (keys, ordering, search, the JSON files)."""

from __future__ import annotations

import pytest

from beaconry import History, Notice, json_store, scrub
from beaconry.scrub import REDACTED

# --------------------------------------------------------------------------- #
# scrub
# --------------------------------------------------------------------------- #

FAKE = {
    "github": "ghp_" + "Ab1" * 12,
    "anthropic": "sk-ant-" + "x9Y" * 10,
    "slack": "xoxb-" + "1234567890-abcdef",
    "aws": "AKIA" + "ABCDEFGHIJKLMNOP",
    "jwt": "eyJhbGciOiJI.eyJzdWIiOiIx.c2lnbmF0dXJl",
    "pypi": "pypi-" + "AgEIcHlwaS5vcmc" * 2,
}


@pytest.mark.parametrize("name", sorted(FAKE))
def test_token_shapes_are_redacted(name):
    out = scrub(f"before {FAKE[name]} after")
    assert FAKE[name] not in out and out.startswith("before ") and out.endswith(" after")


def test_pem_blocks_are_redacted_whole():
    pem = "-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBg\nkqhkiG9w0BAQEF\n-----END PRIVATE KEY-----"
    assert scrub(f"key:\n{pem}\ndone") == f"key:\n{REDACTED}\ndone"


def test_secret_names_redact_values_in_text_and_mappings():
    text = "NTFY_TOPIC=abc-def SIGNING_KEY: zzz api_key='q1' user=bob"
    out = scrub(text)
    assert "abc-def" not in out and "zzz" not in out and "q1" not in out
    assert "user=bob" in out
    assert scrub({"db_password": "pw", "nested": [{"token": "t"}], "count": 2}) == {
        "db_password": REDACTED,
        "nested": [{"token": REDACTED}],
        "count": 2,
    }


def test_literal_secrets_are_replaced_everywhere():
    notice = {"title": "x", "evidence": {"journal": {"u": "posting to mytopic42 failed"}}}
    out = scrub(notice, secrets=["mytopic42", ""])
    assert out["evidence"]["journal"]["u"] == f"posting to {REDACTED} failed"


def test_ordinary_text_survives():
    s = "Disk /: 85% used (12.3 GiB free); deploy 5d044a9; see /opt/app/apps/server_status"
    assert scrub(s) == s


# --------------------------------------------------------------------------- #
# History
# --------------------------------------------------------------------------- #


def _n(source, ts, kind="alert", title="t", **kw):
    return Notice(source=source, ts=ts, kind=kind, title=title, **kw)


@pytest.fixture
def h():
    h = History({})
    h.add(_n("tw", "2026-12-01T10:00:00Z", title="tw: disk"))
    h.add(_n("tw", "2026-12-03T10:00:00Z", kind="resolved", title="tw: 1 resolved"))
    h.add(
        _n(
            "mac",
            "2026-12-02T10:00:00Z",
            title="mac: memory",
            checks=[{"key": "mem", "label": "Memory", "value": "hog: chrome"}],
        )
    )
    return h


def test_latest_by_source_and_kind(h):
    assert h.latest().title == "tw: 1 resolved"
    assert h.latest("mac").title == "mac: memory"
    assert h.latest("tw", kind="alert").title == "tw: disk"
    assert h.latest("nobody") is None


def test_search_filters_and_orders_newest_first(h):
    assert [n.title for n in h.search()] == ["tw: 1 resolved", "mac: memory", "tw: disk"]
    assert [n.title for n in h.search(q="CHROME")] == ["mac: memory"]
    assert [n.source for n in h.search(since="2026-12-02T00:00:00Z")] == ["tw", "mac"]
    assert len(h.search(limit=1)) == 1


def test_ids_are_time_sortable_and_get_round_trips(h):
    nid = h.add(_n("tw", "2026-12-04T09:08:07Z"))
    assert nid.startswith("tw/20261204T090807Z-") and len(nid.rsplit("-", 1)[1]) == 6
    assert h.get(nid).id == nid
    assert h.sources() == ["mac", "tw"]


def test_a_source_name_cannot_escape_its_folder():
    with pytest.raises(ValueError):
        History({}).add(_n("../etc", "2026-12-04T00:00:00Z"))


def test_the_default_store_is_json_files_under_beaconry_home(tmp_path, monkeypatch):
    monkeypatch.setenv("BEACONRY_HOME", str(tmp_path))
    h = History()
    nid = h.add(_n("tw", "2026-12-04T00:00:00Z", tags=("warning",)))
    assert (tmp_path / "history" / (nid + ".json")).is_file()
    assert History().get(nid).tags == ("warning",)


def test_json_store_ignores_foreign_files(tmp_path):
    s = json_store(tmp_path)
    s["a/b"] = {"x": 1}
    (tmp_path / "notes.txt").write_text("hi")
    assert list(s) == ["a/b"] and s["a/b"] == {"x": 1}
