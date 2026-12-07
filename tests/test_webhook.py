import base64, hashlib, hmac, json, os

import pytest

from fastapi.testclient import TestClient  # noqa: E402
from app import main  # noqa: E402

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("LINE_CHANNEL_SECRET", "test-secret")
    monkeypatch.setenv("LINE_REPLY_DISABLED", "1")


def sign(body: bytes, secret="test-secret") -> str:
    return base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest()).decode()


def post(payload, sig="auto"):
    body = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json"}
    if sig == "auto":
        headers["X-Line-Signature"] = sign(body)
    elif sig is not None:
        headers["X-Line-Signature"] = sig
    return client.post("/callback", content=body, headers=headers)


TEXT = {"events": [{"type": "message", "replyToken": "tk", "message": {"type": "text", "text": "hi"}}]}


def test_healthz():
    assert client.get("/healthz").json() == {"status": "ok"}


def test_valid_signature_200_and_replies(monkeypatch):
    sent = []
    monkeypatch.setattr(main, "reply", lambda t, x: sent.append((t, x)))
    assert post(TEXT).status_code == 200
    assert len(sent) == 1 and sent[0][0] == "tk" and "quickReply" in sent[0][1]


def test_wrong_signature_rejected(monkeypatch):
    monkeypatch.setattr(main, "reply", lambda *a: (_ for _ in ()).throw(AssertionError))
    assert post(TEXT, sig=sign(b"x")).status_code == 401


def test_missing_signature_rejected():
    assert post(TEXT, sig=None).status_code == 401


def test_non_text_event_ignored(monkeypatch):
    monkeypatch.setattr(main, "reply", lambda *a: (_ for _ in ()).throw(AssertionError))
    ev = {"events": [{"type": "message", "replyToken": "tk", "message": {"type": "sticker"}},
                     {"type": "follow", "replyToken": "tk2"}]}
    assert post(ev).status_code == 200


def test_empty_verify_events_200():  # LINE Developers「Verify」會送空 events
    assert post({"events": []}).status_code == 200


def test_handler_exception_still_200(monkeypatch):
    monkeypatch.setattr(main, "reply", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    assert post(TEXT).status_code == 200


@pytest.mark.parametrize("payload", [[], None, "x", 1, {"events": "x"}, {"events": {"a": 1}}])
def test_signed_but_wrong_shape_is_400(payload):
    assert post(payload).status_code == 400


def test_signed_bad_json_is_400():
    body = b"not json"
    r = client.post("/callback", content=body, headers={"X-Line-Signature": sign(body)})
    assert r.status_code == 400


def test_malformed_events_skipped(monkeypatch):
    sent = []
    monkeypatch.setattr(main, "reply", lambda t, x: sent.append(t))
    ev = {"events": ["x", 1, None, {"type": "message", "replyToken": "a", "message": "oops", "source": "s"},
                     TEXT["events"][0]]}
    assert post(ev).status_code == 200 and sent == ["tk"]


def test_missing_secret_rejects_and_logs_hint(monkeypatch, caplog):
    monkeypatch.delenv("LINE_CHANNEL_SECRET")
    assert post(TEXT).status_code == 401
    assert "LINE_CHANNEL_SECRET" in caplog.text


def test_missing_token_friendly_log(monkeypatch, caplog):
    monkeypatch.setenv("LINE_REPLY_DISABLED", "0")
    monkeypatch.delenv("LINE_CHANNEL_ACCESS_TOKEN", raising=False)
    assert post(TEXT).status_code == 200
    assert "LINE_CHANNEL_ACCESS_TOKEN" in caplog.text and "Traceback" not in caplog.text


def test_reply_truncates_and_survives_line_error(monkeypatch):
    monkeypatch.setenv("LINE_REPLY_DISABLED", "0")
    monkeypatch.setenv("LINE_CHANNEL_ACCESS_TOKEN", "t")
    calls = []

    class R:
        status_code = 400
        text = "bad"

    monkeypatch.setattr(main.httpx, "post", lambda *a, **k: calls.append(k) or R())
    main.reply("tk", {"type": "text", "text": "x" * 6000})
    assert len(calls[0]["json"]["messages"][0]["text"]) == 5000
