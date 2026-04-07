"""Tests for the OllamaClient."""

from __future__ import annotations

import json

import pytest
import httpx

from services.ollama_client import OllamaClient, OllamaError


@pytest.fixture()
def client() -> OllamaClient:
    return OllamaClient(url="http://ollama-mobius-sales.mobiusdtaas.ai", model="llama3", timeout_s=5, retries=1)


class TestOllamaClientGenerate:
    async def test_successful_response(self, client, respx_mock):
        respx_mock.post("http://ollama-mobius-sales.mobiusdtaas.ai/api/chat").mock(
            return_value=httpx.Response(
                200,
                json={
                    "message": {"role": "assistant", "content": "sounds good"},
                    "model": "llama3",
                    "prompt_eval_count": 20,
                    "eval_count": 8,
                },
            )
        )

        result = await client.generate(
            messages=[{"role": "user", "content": "hello"}],
            temperature=0.5,
            max_tokens=100,
        )

        assert result.text == "sounds good"
        assert result.model == "llama3"
        assert result.tokens_used == 28

    async def test_http_error_raises_ollama_error(self, client, respx_mock):
        respx_mock.post("http://ollama-mobius-sales.mobiusdtaas.ai/api/chat").mock(
            return_value=httpx.Response(500, text="Internal Server Error")
        )

        with pytest.raises(OllamaError):
            await client.generate(
                messages=[{"role": "user", "content": "hello"}],
            )

    async def test_connection_error_raises_ollama_error(self, client, respx_mock):
        respx_mock.post("http://ollama-mobius-sales.mobiusdtaas.ai/api/chat").mock(
            side_effect=httpx.ConnectError("connection refused")
        )

        with pytest.raises(OllamaError):
            await client.generate(messages=[{"role": "user", "content": "hello"}])


class TestOllamaClientClassify:
    async def test_classify_returns_label(self, client, respx_mock):
        respx_mock.post("http://ollama-mobius-sales.mobiusdtaas.ai/api/chat").mock(
            return_value=httpx.Response(
                200,
                json={
                    "message": {"role": "assistant", "content": "greeting"},
                    "model": "llama3",
                    "prompt_eval_count": 10,
                    "eval_count": 1,
                },
            )
        )

        label = await client.classify("hey there!", 'Classify: "{message}"')
        assert label == "greeting"

    async def test_classify_cleans_punctuation(self, client, respx_mock):
        respx_mock.post("http://ollama-mobius-sales.mobiusdtaas.ai/api/chat").mock(
            return_value=httpx.Response(
                200,
                json={
                    "message": {"role": "assistant", "content": "urgent!"},
                    "model": "llama3",
                    "prompt_eval_count": 5,
                    "eval_count": 1,
                },
            )
        )
        label = await client.classify("help now!", 'Classify: "{message}"')
        assert label == "urgent"


class TestHealthCheck:
    async def test_healthy(self, client, respx_mock):
        respx_mock.get("http://ollama-mobius-sales.mobiusdtaas.ai/api/tags").mock(
            return_value=httpx.Response(200, json={"models": []})
        )
        assert await client.health_check() is True

    async def test_unhealthy(self, client, respx_mock):
        respx_mock.get("http://ollama-mobius-sales.mobiusdtaas.ai/api/tags").mock(
            side_effect=httpx.ConnectError("refused")
        )
        assert await client.health_check() is False
