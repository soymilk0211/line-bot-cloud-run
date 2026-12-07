"""重放、並發、超長輸入的安全回歸測試：本機 TestClient 與假 reply，不連外部服務。"""
import base64
import hashlib
import hmac
import json
import logging
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app import i18n, llm, main

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("LINE_CHANNEL_SECRET", "test-secret")
    monkeypatch.setenv("LINE_REPLY_DISABLED", "1")
    monkeypatch.delenv("LLM_FALLBACK_ENABLED", raising=False)
    monkeypatch.delenv("EVENT_MAX_AGE_SEC", raising=False)
    main._seen.clear()
    i18n._prefs.clear()
    llm._calls.clear()
    llm._global.clear()


def post(events):
    body = json.dumps({"events": events}).encode()
    sig = base64.b64encode(hmac.new(b"test-secret", body, hashlib.sha256).digest()).decode()
    return client.post("/callback", content=body, headers={"X-Line-Signature": sig})


def ev(eid="e1", uid="u1", ts=None, text="help"):
    e = {"type": "message", "replyToken": "r", "webhookEventId": eid,
         "source": {"userId": uid}, "message": {"type": "text", "text": text}}
    if ts is not None:
        e["timestamp"] = ts
    return e


@pytest.fixture
def calls(monkeypatch):
    got = []
    monkeypatch.setattr(main, "reply", lambda token, msg: got.append(msg))
    return got


def now_ms():
    return int(time.time() * 1000)


def test_過舊事件被忽略_疑似重放(calls):
    assert post([ev(ts=978307200000)]).status_code == 200  # 2001 年
    assert calls == []


def test_新事件正常處理(calls):
    post([ev(ts=now_ms())])
    assert len(calls) == 1


def test_時間窗可關閉(calls, monkeypatch):
    monkeypatch.setenv("EVENT_MAX_AGE_SEC", "0")
    post([ev(ts=978307200000)])
    assert len(calls) == 1


def test_時間窗設定非整數時退回預設(calls, monkeypatch):
    monkeypatch.setenv("EVENT_MAX_AGE_SEC", "abc")
    post([ev(ts=978307200000)])
    assert calls == []


def test_並發的同一事件只處理一次(monkeypatch):
    got = []

    def slow_reply(token, msg):
        time.sleep(0.3)
        got.append(msg)

    monkeypatch.setattr(main, "reply", slow_reply)
    threads = [threading.Thread(target=post, args=([ev(eid="same")],)) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(got) == 1


def test_處理失敗後可由重送補處理(monkeypatch):
    attempts = []

    def flaky(token, msg):
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("boom")

    monkeypatch.setattr(main, "reply", flaky)
    post([ev(eid="retry")])
    post([ev(eid="retry")])
    assert len(attempts) == 2


def test_超長事件ID不進去重表(calls):
    post([ev(eid="x" * 900_000)])
    assert len(calls) == 1 and not main._seen


def test_超長userId不進記憶體表(calls):
    post([ev(uid="u" * 900_000)])
    assert len(calls) == 1 and not i18n._prefs and not llm._calls


def test_超長文字不拖垮服務():
    start = time.perf_counter()
    msg = main.handle_text("!" * 60_000 + "a")
    assert time.perf_counter() - start < 1.0
    assert msg["type"] == "text"


def test_上游錯誤回應只記錄前段不寫入完整內容(monkeypatch, caplog):
    monkeypatch.setenv("LINE_REPLY_DISABLED", "0")
    monkeypatch.setenv("LINE_CHANNEL_ACCESS_TOKEN", "fake-token")
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(500, text="E" * 200_000))
    with caplog.at_level(logging.ERROR, logger="linebot"):
        main.reply("r", {"type": "text", "text": "hi"})
    assert max(len(r.getMessage()) for r in caplog.records) < 400
