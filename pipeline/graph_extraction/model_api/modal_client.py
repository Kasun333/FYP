"""Send extraction requests to an OpenAI-compatible Modal endpoint."""

import json
from pathlib import Path
from urllib.request import Request, build_opener

from ..common import fingerprint
from ..extract import ChatClient, OllamaSettings


class ModalClient(ChatClient):
    provider = "modal"
    service_name = "Modal"
    raw_subdir = "modal"

    def __init__(self, settings: OllamaSettings, case_dir: Path, *, base_url: str, token: str):
        super().__init__(settings, case_dir)
        self.chat_url = f"{base_url}/chat/completions"
        self._token = token
        # Use the endpoint and model ID to identify compatible checkpoints.
        self.model_digest = fingerprint(["modal-chat-completions-v1", self.chat_url, settings.model])
        self.connection = build_opener()

    def request(self, messages: list[dict], schema: dict, output_budget: int) -> Request:
        body = {
            "model": self.settings.model,
            "messages": messages,
            "stream": False,
            "temperature": 0,
            "max_tokens": output_budget,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "graph_extraction", "schema": schema},
            },
        }
        request = Request(
            self.chat_url,
            json.dumps(body, ensure_ascii=False).encode("utf-8"),
            {"Content-Type": "application/json"},
        )
        request.add_unredirected_header("Authorization", f"Bearer {self._token}")
        return request

    def decode_reply(self, reply: dict) -> dict:
        choices = reply.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise ValueError("Modal returned no chat completion choice.")
        choice = choices[0]
        usage = reply.get("usage") or {}
        finish_reason = choice.get("finish_reason")
        return {
            "done": finish_reason is not None,
            "done_reason": finish_reason,
            "message": choice.get("message"),
            "prompt_eval_count": usage.get("prompt_tokens") if isinstance(usage, dict) else None,
            "eval_count": usage.get("completion_tokens") if isinstance(usage, dict) else None,
        }
