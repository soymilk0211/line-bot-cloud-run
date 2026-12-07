"""webhook 安全回歸測試：本機 TestClient，全部假金鑰，不連任何外部服務。"""
import base64
import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from app import i18n, llm, main

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("LINE_CHANNEL_SECRET", "test-secret")
    monkeypatch.setenv("LINE_REPLY_DISABLED", "1")
    monkeypatch.delenv("LLM_FALLBACK_ENABLED", raising=False)
    main._seen.clear()
    i18n._prefs.clear()
    llm._calls.clear()
    llm._global.clear()


def sign(body: bytes, secret="test-secret") -> str:
    return base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest()).decode()


def post_raw(body: bytes, sig=None):
    headers = {"X-Line-Signature": sign(body) if sig is None else sig}
    return client.post("/callback", content=body, headers=headers)


def event(text="help", eid="e1", uid="u1"):
    return {"type": "message", "replyToken": "r", "webhookEventId": eid,
            "source": {"userId": uid}, "message": {"type": "text", "text": text}}


@pytest.mark.parametrize("sig", ["", "bad", "A" * 10000, sign(b"x", "other-secret")])
def test_無效簽章一律拒絕(sig):
    assert post_raw(b'{"events":[]}', sig or "").status_code == 401


def test_缺少簽章標頭被拒絕():
    assert client.post("/callback", content=b'{"events":[]}').status_code == 401


def test_簽章後竄改內容被拒絕():
    body = b'{"events":[]}'
    assert post_raw(b'{"events":[1]}', sign(body)).status_code == 401


def test_未簽章的畸形JSON先回401而非400():
    assert post_raw(b"{not json", "bad").status_code == 401


def test_超大body在驗簽前被拒絕(monkeypatch):
    monkeypatch.setattr(main, "MAX_BODY_BYTES", 1000)
    r = post_raw(b"x" * 2000, "bad")
    assert r.status_code == 413


def test_分塊傳輸沒有ContentLength也受大小限制(monkeypatch):
    monkeypatch.setattr(main, "MAX_BODY_BYTES", 1000)

    def gen():
        for _ in range(5):
            yield b"x" * 500

    r = client.post("/callback", content=gen(), headers={"X-Line-Signature": "bad"})
    assert r.status_code == 413


def test_ContentLength超過上限在驗簽前回413(monkeypatch):
    monkeypatch.setattr(main, "MAX_BODY_BYTES", 10)
    r = client.post("/callback", content=b"x" * 50, headers={"X-Line-Signature": "bad"})
    assert r.status_code == 413


def test_簽章有效的深層巢狀JSON回400不是500():
    body = b'{"events":' + b"[" * 100000 + b"]" * 100000 + b"}"
    assert post_raw(body).status_code == 400


def test_事件數量超過上限回400():
    body = json.dumps({"events": [event(eid=f"e{i}") for i in range(main.MAX_EVENTS + 1)]}).encode()
    assert post_raw(body).status_code == 400


def test_重送同一webhookEventId只處理一次(monkeypatch):
    calls = []
    monkeypatch.setattr(main, "reply", lambda token, msg: calls.append(token))
    body = json.dumps({"events": [event()]}).encode()
    for _ in range(3):
        assert post_raw(body).status_code == 200
    assert len(calls) == 1


def test_處理失敗的事件不會被標記為已處理(monkeypatch):
    def boom(token, msg):
        raise RuntimeError("x")

    monkeypatch.setattr(main, "reply", boom)
    body = json.dumps({"events": [event()]}).encode()
    assert post_raw(body).status_code == 200
    assert "e1" not in main._seen


def test_自動產生的文件端點已關閉():
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


def test_本機模式日誌不會因換行偽造多行(caplog):
    import logging
    caplog.set_level(logging.INFO, logger="linebot")
    main.reply("t", {"text": "hi\nERROR fake line"})
    assert all("\n" not in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("payload", [[], None, "x", {"events": "x"}, {"events": [1, None, "s"]},
                                      {"events": [{"type": "message", "message": {"text": 5}, "source": 1}]}])
def test_畸形payload不會造成500(payload):
    assert post_raw(json.dumps(payload).encode()).status_code in (200, 400)


def test_空的channel_secret無法用空簽章偽造(monkeypatch):
    monkeypatch.setenv("LINE_CHANNEL_SECRET", "")
    body = b'{"events":[]}'
    assert post_raw(body, sign(body, "")).status_code == 401


def test_錯誤回應與healthz不含金鑰(monkeypatch):
    monkeypatch.setenv("LINE_CHANNEL_ACCESS_TOKEN", "tok-secret-xyz")
    for r in (client.get("/healthz"), post_raw(b"{}", "bad")):
        assert "test-secret" not in r.text and "tok-secret-xyz" not in r.text


def test_全域與個人記憶體狀態有上限(monkeypatch):
    monkeypatch.setattr(i18n, "_PREFS_MAX", 10)
    for i in range(50):
        i18n.resolve_lang(f"u{i}", "hello")
    assert len(i18n._prefs) == 10
    monkeypatch.setattr(llm, "_CALLS_MAX", 10)
    for i in range(50):
        llm._allow(f"u{i}")
    assert len(llm._calls) == 10


def test_LLM全站每分鐘上限(monkeypatch):
    monkeypatch.setenv("LLM_GLOBAL_RATE_PER_MIN", "3")
    assert [llm._allow(f"u{i}") for i in range(5)] == [True, True, True, False, False]
