"""LLM test API: one offline completion, configured options and bounded failures."""

import json
import logging

import pytest

from mayacraft.api import llm
from mayacraft.api.app import create_app
from mayacraft.config import AppConfig, CodexCliConfig, Config, FakeConfig, LimitsConfig, LlmConfig
from mayacraft.providers import FakeProvider, ProviderError
from tests import asgi


class Untouched:
    def __getattribute__(self, name):
        raise AssertionError(f"unrelated dependency touched: {name}")


def app_for(config, tmp_path):
    return create_app(
        config,
        store=Untouched(),
        bus=Untouched(),
        queue=Untouched(),
        controller=Untouched(),
        web_dir=tmp_path / "absent-web",
    )


def call(app, method="POST"):
    status, _, body = asgi.request(app, method, "/api/llm/test")
    return status, json.loads(body)


def test_selected_factory_config_and_exactly_one_tiny_completion(tmp_path, monkeypatch):
    config = Config(
        app=AppConfig(data_dir=tmp_path / "absent-data"),
        llm=LlmConfig(codex_cli=CodexCliConfig(model="fixture", reasoning_effort="low")),
        limits=LimitsConfig(llm_timeout_s=17),
    )
    factories, completions = [], []

    class Provider:
        def complete(self, messages, **options):
            completions.append((messages, options))
            return "<b>OK</b>"

    def factory(options):
        factories.append(options)
        return Provider()

    monkeypatch.setattr(llm, "make_provider", factory)
    app = app_for(config, tmp_path)
    assert factories == completions == []
    assert call(app, "GET")[0] == 405
    assert call(app, "PUT")[0] == 405
    assert factories == completions == []
    assert call(app) == (200, {"status": "ok", "provider": "codex_cli", "reply": "<b>OK</b>"})
    assert factories == [config.llm]
    assert completions == [([{"role": "user", "content": "Reply with OK."}], {"timeout_s": 17})]
    assert not config.app.data_dir.exists()
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("has_response", [False, True])
def test_real_fake_provider_fixture_success_and_exhaustion(tmp_path, has_response):
    responses = tmp_path / "responses"
    responses.mkdir()
    if has_response:
        (responses / "1-test.txt").write_text("offline OK")
    config = Config(llm=LlmConfig(provider="fake", fake=FakeConfig(responses_dir=str(responses))))
    status, body = call(app_for(config, tmp_path))
    if has_response:
        assert (status, body) == (200, {"status": "ok", "provider": "fake", "reply": "offline OK"})
    else:
        assert status == 502
        assert body == {"error": "ProviderError: fake provider exhausted after 0 responses"}
    assert sorted(path.name for path in tmp_path.iterdir()) == ["responses"]


@pytest.mark.parametrize("during_factory", [False, True])
def test_failures_are_bounded_with_original_logged(tmp_path, monkeypatch, caplog, during_factory):
    diagnostic = "<script>offline</script>" + "x" * 1000
    fake = FakeProvider([])
    attempts = []

    def fail(*args, **kwargs):
        attempts.append(True)
        raise ProviderError(diagnostic)

    if during_factory:
        monkeypatch.setattr(llm, "make_provider", fail)
    else:
        monkeypatch.setattr(fake, "complete", fail)
        monkeypatch.setattr(llm, "make_provider", lambda options: fake)
    with caplog.at_level(logging.ERROR, logger=llm.__name__):
        status, body = call(app_for(Config(llm=LlmConfig(provider="fake")), tmp_path))
    assert status == 502
    assert len(body["error"]) == 500
    assert body["error"].startswith("ProviderError: <script>offline</script>")
    assert body["error"].endswith("...")
    assert diagnostic in caplog.text
    assert caplog.records[-1].exc_info[1].args == (diagnostic,)
    assert attempts == [True]
    assert list(tmp_path.iterdir()) == []
