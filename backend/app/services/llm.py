from __future__ import annotations

import base64
import asyncio
import json
import re
from typing import Any

import httpx

from app.core.config import get_settings


def _extract_json(text: str) -> dict[str, Any]:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    code = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    if code:
        try:
            return json.loads(code.group(1))
        except json.JSONDecodeError:
            pass
    brace = re.search(r"\{[\s\S]*\}", text)
    if brace:
        return json.loads(brace.group())
    raise ValueError("无法从模型响应中提取 JSON")


class LLMService:
    def __init__(self):
        self.settings = get_settings()

    async def _post(self, url: str, payload: dict[str, Any]) -> httpx.Response:
        attempts = self.settings.llm_max_retries + 1
        last_error: Exception | None = None
        for attempt in range(attempts):
            try:
                async with httpx.AsyncClient(
                    timeout=self.settings.llm_timeout_seconds
                ) as client:
                    response = await client.post(
                        url,
                        headers={
                            "Authorization": f"Bearer {self.settings.llm_api_key}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    )
                if response.status_code == 429 or response.status_code >= 500:
                    last_error = httpx.HTTPStatusError(
                        f"LLM upstream returned {response.status_code}",
                        request=response.request,
                        response=response,
                    )
                else:
                    response.raise_for_status()
                    return response
            except (httpx.TimeoutException, httpx.RequestError) as exc:
                last_error = exc
            if attempt < attempts - 1:
                await asyncio.sleep(0.5 * (2**attempt))
        if last_error:
            raise last_error
        raise RuntimeError("LLM 请求失败")

    async def complete_json(self, system: str, user: str) -> dict[str, Any]:
        if not self.settings.llm_enabled:
            raise RuntimeError("LLM 未配置")
        base = self.settings.llm_api_base.rstrip("/")
        if not base.endswith("/v1"):
            base = f"{base}/v1"
        payload = {
            "model": self.settings.llm_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.4,
            "response_format": {"type": "json_object"},
        }
        response = await self._post(f"{base}/chat/completions", payload)
        content = response.json()["choices"][0]["message"]["content"]
        return _extract_json(content)

    async def analyze_clothing_image(
        self,
        image_bytes: bytes,
        mime_type: str,
    ) -> dict[str, Any]:
        """用视觉模型把衣物图片转换成受约束的衣物语义。"""
        if not self.settings.llm_enabled:
            raise RuntimeError("视觉模型未配置，请先设置 LLM_API_KEY")
        base = self.settings.llm_api_base.rstrip("/")
        if not base.endswith("/v1"):
            base = f"{base}/v1"
        image = base64.b64encode(image_bytes).decode("ascii")
        system = (
            "你是衣物语义识别器。只输出 JSON，不描述背景，不猜测不存在的品牌。"
            "category 只能是 top/bottom/shoes/accessory；"
            "layer_role 只能是 base/mid/outer/bottom/shoes/accessory。"
        )
        user = (
            "请返回字段：category,name,style_tags,season_tags,usage_tags,color,"
            "formality,layer_role,description,confidence,rain_safe。"
            "formality 取 1-5，confidence 取 0-1；无法判断时使用 unknown，不编造信息。"
            "rain_safe 只根据鞋面是否明显防泼水、鞋底是否防滑判断，非鞋类返回 false。"
        )
        payload = {
            "model": self.settings.llm_model,
            "messages": [
                {"role": "system", "content": system},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:{mime_type};base64,{image}"},
                        },
                    ],
                },
            ],
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
        }
        response = await self._post(f"{base}/chat/completions", payload)
        content = response.json()["choices"][0]["message"]["content"]
        return _extract_json(content)
