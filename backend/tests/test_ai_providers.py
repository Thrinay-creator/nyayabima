import os
from types import SimpleNamespace
import uuid

import pytest

from app.config import settings
from app.database import SessionLocal
from app.models import ClaimCase, Document, DocumentChunk, User
from app.services.ai.base import (
    AINonRetryableError,
    AIResponse,
    AIRetryableError,
    AIUnavailableError,
    BaseAIProvider,
)
from app.services.ai.gemini_provider import GeminiProvider
from app.services.ai.groq_provider import GroqProvider
from app.services.ai.manager import AIProviderManager
from app.services.ai.privacy import redact_pii
from app.services.analyzer import run_claim_analysis


class _FakeProvider(BaseAIProvider):
    def __init__(self, name: str, outcomes: list, configured: bool = True):
        self.name = name
        self._outcomes = list(outcomes)
        self._configured = configured
        self.calls = 0

    def _next(self) -> AIResponse:
        self.calls += 1
        item = self._outcomes.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def generate_structured(self, system_prompt, user_prompt, response_schema=None):
        return self._next()

    def generate_text(self, system_prompt, user_prompt):
        return self._next()

    def chat(self, messages, system_prompt=None, json_mode=False):
        return self._next()

    def health_check(self):
        return {"provider": self.name, "configured": self._configured, "model": f"{self.name}-test", "status": "ready"}


def test_gemini_adapter_success_and_error_classification():
    class FakeModels:
        def __init__(self, fn):
            self._fn = fn

        def generate_content(self, **kwargs):
            return self._fn(**kwargs)

    fake_resp = SimpleNamespace(
        text='{"ok": true}',
        usage_metadata=SimpleNamespace(prompt_token_count=10, candidates_token_count=5, total_token_count=15),
    )
    gp = GeminiProvider(api_key="test-key", model="gemini-2.5-flash", client=SimpleNamespace(models=FakeModels(lambda **_: fake_resp)))
    res = gp.generate_structured("sys", "user")
    assert res.provider == "gemini"
    assert res.usage["total_tokens"] == 15

    # 429 -> AIRetryableError
    gp_429 = GeminiProvider(
        api_key="test-key",
        model="gemini-2.5-flash",
        client=SimpleNamespace(models=FakeModels(lambda **_: (_ for _ in ()).throw(RuntimeError("429 RESOURCE_EXHAUSTED")))),
    )
    with pytest.raises(AIRetryableError):
        gp_429.generate_text("sys", "user")

    # Invalid API key -> AINonRetryableError
    gp_auth = GeminiProvider(
        api_key="bad-key",
        model="gemini-2.5-flash",
        client=SimpleNamespace(models=FakeModels(lambda **_: (_ for _ in ()).throw(RuntimeError("401 API key not valid")))),
    )
    with pytest.raises(AINonRetryableError):
        gp_auth.generate_text("sys", "user")

    # Timeout -> AIRetryableError
    gp_to = GeminiProvider(
        api_key="test-key",
        model="gemini-2.5-flash",
        client=SimpleNamespace(models=FakeModels(lambda **_: (_ for _ in ()).throw(TimeoutError("timed out")))),
    )
    with pytest.raises(AIRetryableError):
        gp_to.chat([{"role": "user", "content": "hi"}])


def test_groq_adapter_success_and_error_classification():
    fake_resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok": true}'))],
        usage=SimpleNamespace(prompt_tokens=12, completion_tokens=8, total_tokens=20),
    )

    class FakeCompletions:
        def __init__(self, fn):
            self._fn = fn

        def create(self, **kwargs):
            return self._fn(**kwargs)

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions(lambda **_: fake_resp)))
    gq = GroqProvider(api_key="gsk-test", model="llama-3.3-70b-versatile", client=fake_client)
    res = gq.generate_structured("sys", "user")
    assert res.provider == "groq"
    assert res.usage["total_tokens"] == 20

    # 5xx -> AIRetryableError
    err_500 = RuntimeError("Internal server error")
    setattr(err_500, "status_code", 503)
    gq_503 = GroqProvider(
        api_key="gsk-test",
        model="llama-3.3-70b-versatile",
        client=SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions(lambda **_: (_ for _ in ()).throw(err_500)))),
    )
    with pytest.raises(AIRetryableError):
        gq_503.generate_text("sys", "user")

    # 401 -> AINonRetryableError
    err_401 = RuntimeError("Invalid API Key")
    setattr(err_401, "status_code", 401)
    gq_401 = GroqProvider(
        api_key="bad",
        model="llama-3.3-70b-versatile",
        client=SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions(lambda **_: (_ for _ in ()).throw(err_401)))),
    )
    with pytest.raises(AINonRetryableError):
        gq_401.generate_text("sys", "user")


def test_manager_primary_success_and_fallback_and_circuit_breaker():
    # 1. Primary success
    p1 = _FakeProvider("gemini", [AIResponse(content="ok", provider="gemini", model="m1")])
    p2 = _FakeProvider("groq", [AIResponse(content="fb", provider="groq", model="m2")])
    mgr = AIProviderManager(providers={"gemini": p1, "groq": p2}, primary_provider="gemini", fallback_provider="groq", max_retries=1, sleep_fn=lambda _: None)
    assert mgr.generate_text("s", "u").provider == "gemini"
    assert p2.calls == 0

    # 2. Primary 429 -> retries -> fallback succeeds
    p1_fail = _FakeProvider(
        "gemini",
        [
            AIRetryableError("429", provider="gemini", code="rate_limit", status_code=429),
            AIRetryableError("429", provider="gemini", code="rate_limit", status_code=429),
        ],
    )
    p2_ok = _FakeProvider("groq", [AIResponse(content="fallback ok", provider="groq", model="m2")])
    mgr2 = AIProviderManager(providers={"gemini": p1_fail, "groq": p2_ok}, primary_provider="gemini", fallback_provider="groq", max_retries=1, sleep_fn=lambda _: None)
    res2 = mgr2.generate_text("s", "u")
    assert res2.provider == "groq"
    assert p1_fail.calls == 2

    # 3. Both unavailable -> AIUnavailableError
    p1_down = _FakeProvider("gemini", [AIRetryableError("503", provider="gemini")])
    p2_down = _FakeProvider("groq", [AIRetryableError("timeout", provider="groq")])
    mgr3 = AIProviderManager(providers={"gemini": p1_down, "groq": p2_down}, primary_provider="gemini", fallback_provider="groq", max_retries=0, sleep_fn=lambda _: None)
    with pytest.raises(AIUnavailableError):
        mgr3.generate_text("s", "u")

    # 4. Invalid API key -> AINonRetryableError, NO fallback
    p1_bad_key = _FakeProvider("gemini", [AINonRetryableError("invalid key", provider="gemini", code="invalid_credentials")])
    p2_unused = _FakeProvider("groq", [AIResponse(content="should not run", provider="groq", model="m2")])
    mgr4 = AIProviderManager(providers={"gemini": p1_bad_key, "groq": p2_unused}, primary_provider="gemini", fallback_provider="groq", max_retries=1, sleep_fn=lambda _: None)
    with pytest.raises(AINonRetryableError):
        mgr4.generate_text("s", "u")
    assert p2_unused.calls == 0

    # 5. Privacy consent blocks fallback when only gemini is permitted
    p1_timeout = _FakeProvider("gemini", [AIRetryableError("timeout", provider="gemini")])
    p2_blocked = _FakeProvider("groq", [AIResponse(content="blocked", provider="groq", model="m2")])
    mgr5 = AIProviderManager(providers={"gemini": p1_timeout, "groq": p2_blocked}, primary_provider="gemini", fallback_provider="groq", max_retries=0, sleep_fn=lambda _: None)
    with pytest.raises(AIUnavailableError):
        mgr5.generate_text("s", "u", allowed_providers={"gemini"})
    assert p2_blocked.calls == 0


def test_malformed_json_fails_cleanly_and_never_fabricates():
    db = SessionLocal()
    try:
        uid = uuid.uuid4()
        cid = uuid.uuid4()
        did = uuid.uuid4()
        db.add(User(user_id=uid, name="T", email=f"mal-{uid.hex[:6]}@example.com", password_hash="x"))
        db.add(ClaimCase(case_id=cid, user_id=uid, title="Malformed JSON Test", insurance_type="health", ai_consent_granted=True, ai_allowed_providers=["gemini"]))
        db.add(Document(document_id=did, case_id=cid, user_id=uid, document_type="policy", storage_backend="local", file_size_bytes=100, original_filename="p.pdf", processing_status="completed", page_count=1))
        db.add(DocumentChunk(document_id=did, case_id=cid, user_id=uid, page_number=1, chunk_index=0, extracted_text="4.2 Emergency hospitalization is covered."))
        db.commit()

        bad_json_provider = _FakeProvider(
            "gemini",
            [
                AIResponse(content="NOT JSON AT ALL", provider="gemini", model="m1"),
                AIResponse(content="STILL NOT JSON", provider="gemini", model="m1"),
            ],
        )
        mgr = AIProviderManager(providers={"gemini": bad_json_provider}, max_retries=0, sleep_fn=lambda _: None)
        with pytest.raises(Exception):
            run_claim_analysis(db, uid, cid, allowed_providers={"gemini"}, manager=mgr)
    finally:
        db.close()


def test_pii_redaction():
    raw = "Contact asha.rao@example.com or +91 9876543210, Aadhaar 1234 5678 9012, PAN ABCDE1234F."
    redacted = redact_pii(raw)
    assert "asha.rao@example.com" not in redacted
    assert "9876543210" not in redacted
    assert "1234 5678 9012" not in redacted
    assert "ABCDE1234F" not in redacted


@pytest.mark.skipif(not settings.GEMINI_API_KEY, reason="GEMINI_API_KEY not set; skipping live Gemini API test.")
def test_live_gemini_provider():
    gp = GeminiProvider(api_key=settings.GEMINI_API_KEY, model=settings.GEMINI_MODEL)
    text_res = gp.generate_text("Reply in 3 words.", "Say hello.")
    assert len(text_res.content) > 0
    res = gp.generate_structured("Return JSON with key status equal to ok.", "Respond now.")
    assert "ok" in res.content.lower()
    chat_res = gp.chat([{"role": "user", "content": "Reply with OK"}])
    assert len(chat_res.content) > 0


@pytest.mark.skipif(not settings.GROQ_API_KEY, reason="GROQ_API_KEY not set; skipping live Groq API test.")
def test_live_groq_provider():
    gq = GroqProvider(api_key=settings.GROQ_API_KEY, model=settings.GROQ_MODEL)
    mgr = AIProviderManager(providers={"groq": gq}, primary_provider="groq", enable_fallback=False, max_retries=2)
    text_res = mgr.generate_text("Be concise.", "Say hello in one short sentence.")
    assert len(text_res.content) > 0
    res = mgr.generate_structured("Return JSON with key status equal to ok.", "Respond now.")
    assert "ok" in res.content.lower()
    chat_res = mgr.chat([{"role": "user", "content": "Reply with OK"}])
    assert len(chat_res.content) > 0
