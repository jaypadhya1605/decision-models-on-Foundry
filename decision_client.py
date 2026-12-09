"""Thin clients for System One-style decision APIs.

Microsoft-Decision (Foundry), Jev (TypeSafe hosted) and OpenJev (self-hosted shim) share one contract:

    POST <url>  {"model", "state", "questions"}  ->  {"model", "answers", "usage"}

so the only per-provider differences are the URL, the model name and authentication.
"""
from __future__ import annotations

import json
import os
import random
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

POC_DIR = Path(__file__).resolve().parent
COGNITIVE_SCOPE = "https://cognitiveservices.azure.com/.default"
RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}
MAX_ATTEMPTS = 6
PROVIDER_ORDER = ("msdecision", "openjev", "jev")


class DecisionAPIError(RuntimeError):
    pass


def load_dotenv(path: Path = POC_DIR / ".env") -> None:
    """Load KEY=VALUE lines into os.environ without overriding variables that are already set."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        value = value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value


class EntraToken:
    """Caches a Microsoft Entra token: DefaultAzureCredential first, then `az account get-access-token`."""

    def __init__(self, scope: str = COGNITIVE_SCOPE):
        self.scope = scope
        self._lock = threading.Lock()
        self._token: str | None = None
        self._expires_on = 0.0
        self._credential = None

    def get(self) -> str:
        with self._lock:
            if self._token is None or time.time() > self._expires_on - 300:
                self._token, self._expires_on = self._fetch()
            return self._token

    def _fetch(self) -> tuple[str, float]:
        sdk_error = None
        try:
            from azure.identity import DefaultAzureCredential

            if self._credential is None:
                self._credential = DefaultAzureCredential(exclude_interactive_browser_credential=True)
            token = self._credential.get_token(self.scope)
            return token.token, float(token.expires_on)
        except ImportError:
            sdk_error = "azure-identity is not installed"
        except Exception as exc:  # fall back to the Azure CLI below
            sdk_error = f"{type(exc).__name__}: {str(exc).splitlines()[0] if str(exc) else ''}"

        az = shutil.which("az") or shutil.which("az.cmd")
        if not az:
            raise DecisionAPIError(f"No Microsoft Entra credential ({sdk_error}). Run 'az login' or set MSDECISION_API_KEY.")
        out = subprocess.run(
            [az, "account", "get-access-token", "--resource", "https://cognitiveservices.azure.com", "-o", "json"],
            capture_output=True, text=True, timeout=120,
        )
        if out.returncode != 0:
            raise DecisionAPIError(f"az account get-access-token failed: {out.stderr.strip()[:300]}")
        data = json.loads(out.stdout)
        expires_on = data.get("expires_on")
        return data["accessToken"], float(expires_on) if expires_on else time.time() + 1800


@dataclass
class Decision:
    provider: str
    ok: bool
    answers: dict = field(default_factory=dict)
    usage: dict = field(default_factory=dict)
    latency_ms: float | None = None
    model: str | None = None
    error: str | None = None
    attempts: int = 1

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Provider:
    key: str
    label: str
    configured: bool
    url: str | None = None
    model: str | None = None
    price_per_mtok: float | None = None
    auth: str = ""
    missing: str = ""
    cost_note: str = ""
    bills_output_tokens: bool = True
    header_factory: Callable[[], dict] | None = field(default=None, repr=False)

    def public_info(self) -> dict:
        """Display-safe description (never includes secrets)."""
        return {
            "key": self.key, "label": self.label, "configured": self.configured, "url": self.url,
            "model": self.model, "price_per_mtok": self.price_per_mtok, "auth": self.auth,
            "missing": self.missing, "cost_note": self.cost_note, "bills_output_tokens": self.bills_output_tokens,
        }

    def decide(self, state, questions: dict, timeout: float = 60.0) -> Decision:
        if not self.configured:
            return Decision(self.key, False, error=f"not configured: {self.missing}")
        body = json.dumps({"model": self.model, "state": state, "questions": questions}).encode("utf-8")
        last_error = ""
        attempt = 0
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                headers = {"Content-Type": "application/json", "Accept": "application/json"}
                if self.header_factory:
                    headers.update(self.header_factory())
            except Exception as exc:
                return Decision(self.key, False, error=f"authentication failed: {exc}", attempts=attempt)
            request = urllib.request.Request(self.url, data=body, headers=headers, method="POST")
            started = time.perf_counter()
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    raw = response.read()
                latency_ms = (time.perf_counter() - started) * 1000
                payload = json.loads(raw)
                answers = payload.get("answers") if isinstance(payload, dict) else None
                if not isinstance(answers, dict):
                    return Decision(self.key, False, latency_ms=latency_ms, error="response has no answers object", attempts=attempt)
                return Decision(self.key, True, answers, payload.get("usage") or {}, latency_ms, payload.get("model"), attempts=attempt)
            except urllib.error.HTTPError as exc:
                detail = exc.read()[:400].decode("utf-8", "replace")
                last_error = f"HTTP {exc.code}: {detail}"
                if exc.code not in RETRYABLE_STATUS:
                    break
                delay = _retry_after_seconds(exc.headers) or min(2 ** attempt, 30)
            except (json.JSONDecodeError, UnicodeDecodeError):
                return Decision(self.key, False, error="invalid JSON in response", attempts=attempt)
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
                last_error = f"{type(exc).__name__}: {getattr(exc, 'reason', exc)}"
                if attempt >= 3:
                    break
                delay = 2 ** attempt
            if attempt < MAX_ATTEMPTS:
                time.sleep(delay + random.random() * 0.5)
        return Decision(self.key, False, error=last_error, attempts=attempt)


def _retry_after_seconds(headers) -> float | None:
    if headers is None:
        return None
    for name, scale in (("retry-after-ms", 0.001), ("x-ms-retry-after-ms", 0.001), ("retry-after", 1.0)):
        value = headers.get(name)
        if value:
            try:
                return min(float(value) * scale, 60.0)
            except ValueError:
                continue
    return None


def _price(env, name: str, default: float | None) -> float | None:
    value = env.get(name)
    if value in (None, ""):
        return default
    try:
        return float(value)
    except ValueError:
        return default


def _static_headers(headers: dict) -> Callable[[], dict]:
    return lambda: dict(headers)


def _ensure_systemone(url: str) -> str:
    url = url.rstrip("/")
    return url if url.endswith("/v1/systemone") else url + "/v1/systemone"


def build_providers(env=None) -> dict[str, Provider]:
    """Create every provider from environment variables; unconfigured providers say what is missing."""
    env = os.environ if env is None else env
    providers: dict[str, Provider] = {}

    endpoint = env.get("MSDECISION_ENDPOINT", "").strip().rstrip("/")
    deployment = env.get("MSDECISION_DEPLOYMENT", "").strip()
    ms_price = _price(env, "MSDECISION_PRICE_PER_MTOK", 0.046)
    if endpoint and deployment:
        api_key = env.get("MSDECISION_API_KEY", "").strip()
        if api_key:
            headers, auth = _static_headers({"api-key": api_key}), "API key"
        else:
            token = EntraToken()
            headers, auth = (lambda: {"Authorization": f"Bearer {token.get()}"}), "Microsoft Entra ID (keyless)"
        url = endpoint if endpoint.endswith("/v1/systemone") else endpoint + "/providers/microsoft/v1/systemone"
        providers["msdecision"] = Provider(
            "msdecision", "Microsoft-Decision-1.1 (Foundry)", True, url, deployment, ms_price, auth,
            cost_note="Pay per use; output tokens are free", bills_output_tokens=False, header_factory=headers)
    else:
        providers["msdecision"] = Provider(
            "msdecision", "Microsoft-Decision-1.1 (Foundry)", False, price_per_mtok=ms_price,
            missing="set MSDECISION_ENDPOINT and MSDECISION_DEPLOYMENT", bills_output_tokens=False)

    openjev_url = env.get("OPENJEV_URL", "").strip()
    openjev_price = _price(env, "OPENJEV_PRICE_PER_MTOK", None)
    openjev_note = "Self-hosted GPU: fixed cost per node (for example Azure NC40ads H100 v5 at $6.98/hour PAYG, East US 2)"
    if openjev_url:
        openjev_key = env.get("OPENJEV_API_KEY", "").strip()
        providers["openjev"] = Provider(
            "openjev", "OpenJev (self-hosted, Qwen-based)", True, _ensure_systemone(openjev_url),
            env.get("OPENJEV_MODEL", "openjev").strip() or "openjev", openjev_price,
            "Bearer token" if openjev_key else "none", cost_note=openjev_note,
            header_factory=_static_headers({"Authorization": f"Bearer {openjev_key}"}) if openjev_key else None)
    else:
        providers["openjev"] = Provider(
            "openjev", "OpenJev (self-hosted, Qwen-based)", False, price_per_mtok=openjev_price,
            missing="set OPENJEV_URL, for example http://<host>:3000/v1/systemone", cost_note=openjev_note)

    jev_key = (env.get("JEV_API_KEY") or env.get("TYPESAFE_API_KEY") or "").strip()
    jev_price = _price(env, "JEV_PRICE_PER_MTOK", 0.042)
    if jev_key:
        providers["jev"] = Provider(
            "jev", "Jev (TypeSafe hosted)", True, _ensure_systemone(env.get("JEV_URL", "https://api.typesafe.ai/v1/systemone")),
            env.get("JEV_MODEL", "jev-1.14.0").strip() or "jev-1.14.0", jev_price, "TypeSafe API key",
            cost_note="Pay per use (third-party SaaS)", header_factory=_static_headers({"Authorization": f"Bearer {jev_key}"}))
    else:
        providers["jev"] = Provider(
            "jev", "Jev (TypeSafe hosted)", False, price_per_mtok=jev_price, missing="set JEV_API_KEY (TypeSafe API key)")

    return providers


def select_providers(spec: str, providers: dict[str, Provider]) -> list[Provider]:
    """'all' keeps every provider (unconfigured ones are reported as such); otherwise a comma-separated list."""
    if not spec or spec.strip().lower() == "all":
        return [providers[k] for k in PROVIDER_ORDER]
    chosen = []
    for key in (part.strip().lower() for part in spec.split(",")):
        if key not in providers:
            raise SystemExit(f"Unknown provider '{key}'. Choose from: {', '.join(PROVIDER_ORDER)}")
        chosen.append(providers[key])
    return chosen
