"""Text-only OpenAI-compatible chat, with explicit provider selection and no fallback."""
from __future__ import annotations

import getpass
import ipaddress
import json
import os
from pathlib import Path
import queue
import ssl
import threading
from urllib import error, request, parse

from .core import Repository

MODEL = "gpt-4.1-mini"
OMNI_MODEL = "cx/gpt-6-sol"
OMNI_BASE = "http://localhost:20128/v1"
ENDPOINT = "https://api.openai.com/v1/chat/completions"
SYSTEM = ("You are Byte, a warm, practical pocket companion. Keep replies concise, "
          "usually under 80 words, for a 320x170 display. Use plain text. You can chat "
          "and suggest small steps, but cannot access the device, change timers, run "
          "commands or monitor the user. Never imply you performed such actions.")


def config_path():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home()/".config") / "byte-cardputerzero/ai.json"


def validate_base_url(value):
    if not isinstance(value, str) or len(value) > 500 or any(c.isspace() for c in value):
        raise ValueError("Invalid base URL")
    url = parse.urlsplit(value)
    if url.scheme not in ("http", "https") or not url.hostname or url.username is not None or url.password is not None or url.query or url.fragment:
        raise ValueError("Use a base URL without embedded credentials, query or fragment")
    try:
        port = url.port
    except ValueError:
        raise ValueError("Invalid server port") from None
    if port == 0 or url.path.rstrip("/").split("/")[-1] != "v1":
        raise ValueError("Base URL must end in /v1")
    if url.scheme == "http":
        try:
            address = ipaddress.ip_address(url.hostname)
            local = address.is_loopback or address in ipaddress.ip_network("10.0.0.0/8") or address in ipaddress.ip_network("172.16.0.0/12") or address in ipaddress.ip_network("192.168.0.0/16")
        except ValueError:
            local = url.hostname == "localhost"
        if not local:
            raise ValueError("Plain HTTP is supported only for localhost or a private LAN address")
    return value.rstrip("/")


def normalize_config(value):
    if not isinstance(value, dict):
        raise ValueError("Invalid AI configuration")
    # Legacy 0.2.0 files explicitly contained an OpenAI key. Never guess a new provider.
    provider = value.get("provider", "openai")
    if provider not in ("omniroute", "openai"):
        raise ValueError("Unknown AI provider")
    key = value.get("api_key", "")
    model = value.get("model", OMNI_MODEL if provider == "omniroute" else MODEL)
    if not isinstance(key, str) or any(c.isspace() for c in key) or (not key and provider == "openai"):
        raise ValueError("Invalid API key")
    if not isinstance(model, str) or not 1 <= len(model) <= 100 or not model.isascii() or any(c.isspace() for c in model):
        raise ValueError("Invalid model")
    base = validate_base_url(value.get("base_url", OMNI_BASE)) if provider == "omniroute" else "https://api.openai.com/v1"
    return {"provider": provider, "base_url": base, "api_key": key, "model": model}


def read_config(path=None):
    path = Path(path or config_path())
    if not path.exists():
        return None
    if path.stat().st_size > 16384 or path.stat().st_mode & 0o077:
        raise ValueError("AI configuration must be private (chmod 600) and small")
    return normalize_config(json.loads(path.read_text()))


def configure(provider="omniroute"):
    if not os.isatty(0):
        raise ValueError("Use an interactive SSH terminal to configure AI privately")
    if provider == "omniroute":
        base = input(f"OmniRoute base URL [{OMNI_BASE}] (use your Mac IP on Cardputer): ").strip() or OMNI_BASE
        base = validate_base_url(base)
        model = input(f"Model [{OMNI_MODEL}]: ").strip() or OMNI_MODEL
        key = getpass.getpass("OmniRoute key (hidden; Enter for none): ").strip()
        value = {"provider":"omniroute", "base_url":base, "model":model, "api_key":key}
    else:
        print("Direct OpenAI API usage has separate API billing.")
        key = getpass.getpass("OpenAI API key (hidden): ").strip()
        model = input(f"Model [{MODEL}]: ").strip() or MODEL
        value = {"provider":"openai", "model":model, "api_key":key}
    value = normalize_config(value)
    Repository._atomic_write(config_path(), (json.dumps(value)+"\n").encode())
    print("AI configuration saved privately. Reopen Byte to use it. No request was sent.")


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class ChatClient:
    def __init__(self, config):
        self.config = normalize_config(config)

    def complete(self, messages):
        omni = self.config["provider"] == "omniroute"
        payload = {"model": self.config["model"], "messages": [
            {"role": "system", "content": SYSTEM}, *messages], "stream": False}
        if not omni:
            payload.update(max_completion_tokens=600, store=False)
        headers = {"Content-Type":"application/json", "User-Agent":"Byte-CardputerZero/0.2.1"}
        if self.config["api_key"]:
            headers["Authorization"] = "Bearer " + self.config["api_key"]
        if omni:
            headers.update({"X-OmniRoute-No-Cache":"true", "x-omniroute-no-memory":"true"})
        req = request.Request(self.config["base_url"]+"/chat/completions", data=json.dumps(payload).encode(), headers=headers)
        handlers = [NoRedirect(), request.HTTPSHandler(context=ssl.create_default_context())]
        if omni:
            # The explicitly selected gateway is reached directly, without an ambient HTTP proxy.
            handlers.append(request.ProxyHandler({}))
        opener = request.build_opener(*handlers)
        try:
            with opener.open(req, timeout=45 if omni else 25) as response:
                data = response.read(131073)
            if len(data) > 131072:
                raise ValueError("Reply exceeded the size limit")
            result = json.loads(data)
            message = result["choices"][0]["message"]
            text = message.get("content") or message.get("refusal")
            if not isinstance(text, str) or not text.strip():
                raise ValueError("The model returned no text")
            return text.strip()[:8000]
        except error.HTTPError as exc:
            exc.close()
            messages = {401: "Gateway access rejected. Check OmniRoute settings." if omni else "API key rejected. Run --configure-ai again.",
                        403: "Access denied for the selected model.",
                        404: "Model unavailable. Check your model setting.",
                        429: "Quota or rate limit reached. Check your AI provider."}
            raise RuntimeError(messages.get(exc.code, "AI service error. Try again later.")) from None
        except (error.URLError, TimeoutError, OSError):
            raise RuntimeError("Cannot reach OmniRoute. Check Mac and Wi-Fi." if omni else "Connection failed. Check Wi-Fi and try again.") from None
        except (ValueError, KeyError, IndexError, TypeError):
            raise RuntimeError("The AI reply could not be read. Try again.") from None


# Backward-compatible import for existing callers; transport has no automatic fallback.
OpenAIClient = ChatClient


class ChatSession:
    def __init__(self, path, client=None, config_file=None):
        self.path = Path(path)
        self.messages = []
        self.save_history = False
        self.busy = False
        self.error = ""
        self.client = client
        self.closed = False
        self.results = queue.Queue(maxsize=1)
        if client is None:
            try:
                config = read_config(config_file)
                self.client = ChatClient(config) if config else None
            except (OSError, ValueError):
                self.error = "AI settings need attention. Run --configure-ai."
        self._load()

    @staticmethod
    def bounded(messages):
        result, count = [], 0
        for row in reversed(messages[-24:]):
            if not isinstance(row, dict) or row.get("role") not in ("user", "assistant") or not isinstance(row.get("content"), str):
                raise ValueError("Invalid chat history")
            text = row["content"][:8000]
            if count + len(text) > 16000:
                break
            count += len(text)
            result.insert(0, {"role": row["role"], "content": text})
        while result and result[0]["role"] != "user":
            result.pop(0)
        return result

    def _load(self):
        try:
            if not self.path.exists():
                return
            if self.path.stat().st_size > 100000:
                raise ValueError("Chat history too large")
            data = json.loads(self.path.read_text())
            if not isinstance(data, dict) or data.get("version") != 1 or type(data.get("save_history")) is not bool or not isinstance(data.get("messages"), list):
                raise ValueError("Invalid chat history")
            self.save_history = data["save_history"]
            self.messages = self.bounded(data["messages"]) if self.save_history else []
        except (OSError, ValueError, TypeError):
            self.error = "Saved conversation could not be loaded."

    def persist(self):
        if self.save_history:
            Repository._atomic_write(self.path, (json.dumps({"version":1,"save_history":True,
                "messages": self.bounded(self.messages)})+"\n").encode())
        elif self.path.exists():
            self.path.unlink()

    def toggle_history(self):
        self.save_history = not self.save_history
        self.persist()

    def clear(self):
        if not self.busy:
            self.messages, self.error = [], ""
            self.persist()

    def send(self, text):
        text = text.strip()[:1000]
        if not text or self.busy:
            return False
        if self.client is None:
            self.error = "Set up OmniRoute: byte-cardputerzero --configure-ai"
            return False
        self.messages = self.bounded([*self.messages, {"role":"user","content":text}])
        self.busy, self.error = True, ""
        context = [dict(row) for row in self.messages]
        self.persist()
        def work():
            try:
                value = self.client.complete(context)
                result = (True, value)
            except RuntimeError as exc:
                result = (False, str(exc))
            except Exception:
                result = (False, "AI request failed. Try again.")
            if not self.closed:
                self.results.put_nowait(result)
        threading.Thread(target=work, daemon=True, name="byte-chat-request").start()
        return True

    def poll(self):
        try:
            success, value = self.results.get_nowait()
        except queue.Empty:
            return False
        self.busy = False
        if success:
            self.messages = self.bounded([*self.messages, {"role":"assistant","content":value}])
        else:
            self.error = value
        self.persist()
        return True

    def close(self):
        self.closed = True
