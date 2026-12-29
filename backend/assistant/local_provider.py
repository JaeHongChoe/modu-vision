"""On-premises OpenAI-compatible provider (Chat Completions) for sites without internet access.

The administrator stores one base address. Every request goes to that address only:

* the host is resolved for each request and every resolved address must lie inside the networks
  the installation allows (``MODU_ASSISTANT_LOCAL_NETWORKS``, default: private and loopback ranges);
  the connection is then pinned to the checked address, so a later DNS answer cannot redirect it;
* redirects are refused, proxy environment variables are ignored (``trust_env=False``);
* paths are fixed (``/chat/completions``, ``/models``) under the stored base path.

The provider receives the same filtered context as the external provider: no photo bytes, and
file names only when the administrator allowed them.
"""

import asyncio
import ipaddress
import json
import os
import re
import socket
import ssl
from urllib.parse import urlsplit

import httpx

from .provider import BudgetExceeded, INSTRUCTIONS
from .replies import InvalidReply, require_text

NETWORKS_ENV = "MODU_ASSISTANT_LOCAL_NETWORKS"
DEFAULT_NETWORKS = (
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "100.64.0.0/10",
    "127.0.0.0/8",
    "::1/128",
    "fc00::/7",
)
MODEL_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,199}$"
MAX_CA_BYTES = 65536
PROBE_SECONDS = 30
PROBE_TOOL = "report_status"
TOOLLESS = (
    " 이 연결에서는 도구를 사용할 수 없습니다. 제품에서 작업을 수행했다고 말하지 말고,"
    " 사용자가 화면에서 직접 할 방법을 짧게 안내하십시오."
)

# Server-side sentences for the same codes the web maps in messages.assistantLocal.ts.
MESSAGES = {
    "assistant_local_address": "허용된 사내 네트워크 밖의 주소이므로 연결하지 않았습니다.",
    "assistant_local_url": "주소 형식을 확인하십시오. http 또는 https 주소만 쓸 수 있습니다.",
    "assistant_local_unresolved": "주소의 이름을 찾지 못했습니다.",
    "assistant_local_networks": "설치 환경의 허용 네트워크 설정이 올바르지 않습니다.",
    "assistant_local_ca": "인증 기관 인증서를 읽지 못했습니다.",
    "assistant_local_unreachable": "사내 모델 서버에 연결하지 못했습니다.",
    "assistant_local_tls": "사내 모델 서버의 인증서를 확인하지 못했습니다.",
    "assistant_local_probe_timeout": "사내 모델 서버가 30초 안에 응답하지 않았습니다.",
    "assistant_local_timeout": "사내 모델 서버가 제한 시간 안에 응답하지 않았습니다.",
    "assistant_local_key_confirm": "저장된 키를 새 주소에서도 사용할지 확인하십시오.",
    "assistant_key_format": "키에 앞뒤 공백이나 보낼 수 없는 문자가 있습니다. 발급받은 키를 다시 입력하십시오.",
    "assistant_local_auth": "사내 모델 서버가 키를 거부했습니다.",
    "assistant_local_not_found": "주소에서 OpenAI 호환 API를 찾지 못했습니다.",
    "assistant_local_model": "사내 모델 서버에 지정한 모델이 없습니다.",
    "assistant_local_redirect": "사내 모델 서버가 다른 주소로 안내해 따르지 않았습니다.",
    "assistant_local_status": "사내 모델 서버가 요청을 처리하지 못했습니다.",
    "assistant_local_format": "사내 모델 서버의 응답 형식을 확인할 수 없습니다.",
    "assistant_local_tool_format": "모델이 도구 호출을 올바른 형식으로 돌려주지 않았습니다.",
}


class LocalProviderError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code

    @property
    def message(self):
        return MESSAGES[self.code]


def networks():
    raw = os.environ.get(NETWORKS_ENV, "").strip()
    items = [part.strip() for part in raw.split(",") if part.strip()] if raw else DEFAULT_NETWORKS
    try:
        return [ipaddress.ip_network(item, strict=False) for item in items]
    except ValueError:
        raise LocalProviderError("assistant_local_networks") from None


def allowed(address, nets=None):
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return any(ip in net for net in (networks() if nets is None else nets))


def normalize_url(url):
    """Return the stored form of a base address, or raise LocalProviderError('assistant_local_url')."""
    if not isinstance(url, str) or len(url) > 300 or not url.isprintable() or " " in url:
        raise LocalProviderError("assistant_local_url")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise LocalProviderError("assistant_local_url") from None
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or port == 0
        or parts.netloc.endswith(":")
        or "?" in url
        or "#" in url
        or "\\" in url
        or any(seg in (".", "..") for seg in parts.path.split("/"))
    ):
        raise LocalProviderError("assistant_local_url")
    host = parts.hostname
    netloc = f"[{host}]" if ":" in host else host
    if port is not None:
        netloc += f":{port}"
    return f"{parts.scheme}://{netloc}{parts.path.rstrip('/')}"


def check_ca(pem):
    if pem is None:
        return None
    if (
        not pem.isascii()
        or "\x00" in pem
        or "PRIVATE KEY-----" in pem
        or len(pem) > MAX_CA_BYTES
        or "-----BEGIN CERTIFICATE-----" not in pem
    ):
        raise LocalProviderError("assistant_local_ca")
    try:
        ssl.create_default_context(cadata=pem)
    except (ssl.SSLError, ValueError):
        raise LocalProviderError("assistant_local_ca") from None
    trimmed = pem.strip()
    return trimmed if len(trimmed) == MAX_CA_BYTES else trimmed + "\n"


async def resolve(host, port):
    """Every address the name resolves to must be allowed; return the first one."""
    nets = networks()
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        addresses = [str(literal)]
    else:
        try:
            infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except (socket.gaierror, UnicodeError):
            raise LocalProviderError("assistant_local_unresolved") from None
        addresses = list(dict.fromkeys(info[4][0] for info in infos))
    if not addresses or not all(allowed(a, nets) for a in addresses):
        raise LocalProviderError("assistant_local_address")
    return addresses[0]


async def check_url(url):
    url = normalize_url(url)
    parts = urlsplit(url)
    await resolve(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))
    return url


def chat_tool(tool):
    return dict(type="function", function=dict(
        name=tool["name"], description=tool.get("description", ""), parameters=tool["parameters"],
    ))


def refused_tools(response):
    """The server says it cannot take a tool list: vLLM 400 without a tool parser, llama.cpp 500
    without --jinja, Ollama 400 "does not support tools", TGI 422. Other 4xx/5xx stay errors."""
    status = response.status_code
    text = response.text.lower()
    return status == 501 or (status in (400, 404, 422, 500) and ("tool" in text or "function" in text))


THINK = re.compile(r"<think>.*?</think>", re.S)


def textual_tool_call(text):
    """Models without a tool parser on the server often print the call as text."""
    if "<tool_call>" in text or "<|python_tag|>" in text:
        return True
    stripped = text.strip().strip("`").removeprefix("json").strip()
    if stripped.startswith("{"):
        try:
            value = json.loads(stripped)
        except ValueError:
            return False
        return isinstance(value, dict) and "name" in value and ("arguments" in value or "parameters" in value)
    return False


def probe_call_supported(calls):
    """The trial requests a single tool with exactly one expected argument."""
    if len(calls) != 1 or not isinstance(calls[0], dict) or calls[0].get("type", "function") != "function":
        return False
    function = calls[0].get("function")
    if not isinstance(function, dict) or function.get("name") != PROBE_TOOL:
        return False
    arguments = function.get("arguments")
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except (ValueError, RecursionError):
            return False
    return arguments == {"status": "ok"}


def model_list(listing, requested):
    """Return distinct selectable names. Keep the requested entry even beyond the display limit."""
    rows = listing.get("data") if isinstance(listing, dict) else None
    if not isinstance(rows, list):
        return None, None
    names = sorted({row["id"] for row in rows if isinstance(row, dict) and isinstance(row.get("id"), str)
                    and re.fullmatch(MODEL_PATTERN, row["id"])})
    if rows and not names:
        return None, None
    if len(names) <= 50:
        return names, None
    sample = names[:50]
    if requested in names and requested not in sample:
        sample[-1] = requested
    return sample, len(names)


class LocalProvider:
    """Same turn interface as OpenAIProvider, against one administrator-configured address."""

    local = True

    def __init__(self, url, model, key=None, ca=None, tools=None, transport=None):
        self.url = normalize_url(url)
        self.model, self.key, self.ca, self.transport = model, key, ca, transport
        # None: not tested yet; False: the connection test or this run found no tool calling.
        self.tools = tools
        self.toolless_notice = False
        # A provider belongs to one run or probe. A single estimate affects its cumulative total.
        self.estimated = False

    def _verify(self):
        context = ssl.create_default_context()
        if self.ca:
            context.load_verify_locations(cadata=self.ca)
        return context

    async def _send(self, method, path, payload=None, timeout=300.0):
        parts = urlsplit(self.url)
        port = parts.port or (443 if parts.scheme == "https" else 80)
        address = await resolve(parts.hostname, port)
        pinned = f"[{address}]" if ":" in address else address
        target = f"{parts.scheme}://{pinned}:{port}{parts.path}{path}"
        headers = {"Host": urlsplit(self.url).netloc, "Accept": "application/json"}
        if self.key:
            headers["Authorization"] = "Bearer " + self.key
        extensions = {}
        if parts.scheme == "https" and parts.hostname != address:
            extensions["sni_hostname"] = parts.hostname
        try:
            async with httpx.AsyncClient(
                transport=self.transport,
                trust_env=False,
                follow_redirects=False,
                verify=self._verify() if parts.scheme == "https" else True,
                timeout=httpx.Timeout(timeout, connect=10.0),
            ) as client:
                request = client.build_request(method, target, json=payload, headers=headers,
                                               extensions=extensions)
                response = await client.send(request)
        except httpx.ConnectError as exc:
            if isinstance(exc.__cause__, ssl.SSLError) or "CERTIFICATE" in str(exc).upper() or "SSL" in str(exc).upper():
                raise LocalProviderError("assistant_local_tls") from None
            raise LocalProviderError("assistant_local_unreachable") from None
        except httpx.TimeoutException:
            raise LocalProviderError("assistant_local_timeout") from None
        except httpx.HTTPError:
            raise LocalProviderError("assistant_local_unreachable") from None
        if response.is_redirect or 300 <= response.status_code < 400:
            raise LocalProviderError("assistant_local_redirect")
        return response

    @staticmethod
    def _raise_for(response):
        status = response.status_code
        if status in (401, 403):
            raise LocalProviderError("assistant_local_auth")
        if status == 404:
            text = response.text.lower()
            raise LocalProviderError("assistant_local_model" if "model" in text else "assistant_local_not_found")
        raise LocalProviderError("assistant_local_status")

    @staticmethod
    def _json(response):
        try:
            data = response.json()
            message = data["choices"][0]["message"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise LocalProviderError("assistant_local_format") from None
        if (
            not isinstance(message, dict)
            or (message.get("content") is not None and not isinstance(message["content"], str))
            or (message.get("tool_calls") is not None and not isinstance(message["tool_calls"], list))
        ):
            raise LocalProviderError("assistant_local_format")
        return data, message

    def _usage(self, data, payload, text):
        usage = data.get("usage") if isinstance(data, dict) else None
        total = usage.get("total_tokens") if isinstance(usage, dict) else None
        if type(total) is int and total >= 0:
            return total
        self.estimated = True
        # Some servers omit usage; count conservatively so budgets still bind.
        return (len(json.dumps(payload, ensure_ascii=False).encode()) + len(text.encode())) // 3 + 1

    async def _chat(self, messages, max_tokens, tools=None):
        payload = dict(model=self.model, messages=messages, max_tokens=max_tokens, temperature=0)
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        response = await self._send("POST", "/chat/completions", payload)
        return payload, response

    async def probe(self):
        # One deadline covers address lookup, both chats and the optional model list.
        try:
            return await asyncio.wait_for(self._probe_requests(), PROBE_SECONDS)
        except asyncio.TimeoutError:
            raise LocalProviderError("assistant_local_probe_timeout") from None

    async def _probe_requests(self):
        """Short tool-free request, then one tool-calling request, then the served model list."""
        payload, response = await self._chat([{"role": "user", "content": "Reply OK."}], 16)
        if not response.is_success:
            self._raise_for(response)
        data, message = self._json(response)
        answer = THINK.sub("", message.get("content") or "").strip()
        try:
            require_text(answer)
            if len(answer) > 200:
                require_text(answer[:200])
        except InvalidReply:
            raise LocalProviderError("assistant_local_format") from None
        if "<think>" in answer or "</think>" in answer:
            raise LocalProviderError("assistant_local_format")
        tokens = self._usage(data, payload, answer)
        tool = dict(type="function", function=dict(
            name=PROBE_TOOL, description="Report that the connection works.",
            parameters={"type": "object", "properties": {"status": {"type": "string", "enum": ["ok"]}},
                        "required": ["status"]},
        ))
        payload, response = await self._chat(
            [{"role": "user", "content": f"Call the {PROBE_TOOL} tool with status ok. Do not answer in text."}],
            64, [tool])
        supported = False
        if refused_tools(response):
            supported = False
        elif not response.is_success:
            self._raise_for(response)
        else:
            data, message = self._json(response)
            supported = probe_call_supported(message.get("tool_calls") or [])
            tokens += self._usage(data, payload, "")
        models, total = None, None
        try:
            listed = await self._send("GET", "/models", timeout=15.0)
            if listed.is_success:
                models, total = model_list(listed.json(), self.model)
        except (LocalProviderError, ValueError, RecursionError):
            pass
        result = dict(answer=answer[:200], tokens=tokens, toolCalling=supported, models=models)
        if total is not None:
            result["modelsTotal"] = total
        if self.estimated:
            result["tokensEstimated"] = True
        return result

    async def turn(self, context, tools, limit):
        instructions = INSTRUCTIONS + (TOOLLESS if self.tools is False or not tools else "")
        messages = [
            {"role": "system", "content": instructions},
            {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
        ]
        offered = [chat_tool(t) for t in tools] if tools and self.tools is not False else None
        reserve = len(json.dumps(dict(messages=messages, tools=offered), ensure_ascii=False).encode()) // 3 + 256
        if limit - reserve < 16:
            raise BudgetExceeded()
        max_tokens = min(2048, limit - reserve)
        payload, response = await self._chat(messages, max_tokens, offered)
        if offered and self.tools is None and refused_tools(response):
            # The server refused the tool list: answer in text only for the rest of this run.
            self.tools = False
            return await self.turn(context, tools, limit)
        if not response.is_success:
            self._raise_for(response)
        data, message = self._json(response)
        text = THINK.sub("", message.get("content") or "").strip()
        usage = self._usage(data, payload, text)
        # A tool-less retry must remain an explanation even if the server ignores the tool list.
        if not offered and (message.get("tool_calls") or message.get("function_call") or textual_tool_call(text)):
            return ("final", {
                "text": "이 연결은 설명만 제공합니다. 요청한 작업은 실행하지 않았습니다. 해당 화면에서 직접 진행하십시오.",
                "toolless": True,
            }), usage
        for call in message.get("tool_calls") or []:
            function = call.get("function") if isinstance(call, dict) else None
            if not isinstance(function, dict) or not isinstance(function.get("name"), str):
                continue
            if function["name"] == "final":
                # "final" is an internal return value, never a tool sent to the provider.
                raise LocalProviderError("assistant_local_tool_format")
            arguments = function.get("arguments") or {}
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments) if arguments.strip() else {}
                except ValueError:
                    raise LocalProviderError("assistant_local_tool_format") from None
            if not isinstance(arguments, dict):
                raise LocalProviderError("assistant_local_tool_format")
            return (function["name"], arguments), usage
        if offered and textual_tool_call(text):
            raise LocalProviderError("assistant_local_tool_format")
        if not text:
            raise LocalProviderError("assistant_local_format")
        final = {"text": text}
        if self.tools is False:
            final["toolless"] = True
        return ("final", final), usage
