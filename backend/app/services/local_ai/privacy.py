"""
Strict local-only URL and privacy validator for SmartLedger Local AI.
Guarantees zero cloud AI APIs and zero automatic cloud fallback.
"""
from __future__ import annotations

import ipaddress
from urllib.parse import urlparse

BLOCKED_CLOUD_AI_HOSTS = (
    "openai.com",
    "anthropic.com",
    "googleapis.com",
    "generativelanguage.googleapis.com",
    "cohere.ai",
    "cohere.com",
    "mistral.ai",
    "openrouter.ai",
    "together.xyz",
    "groq.com",
    "perplexity.ai",
    "huggingface.co",
    "amazonaws.com",
    "azure.com",
    "deepseek.com",
)

ALLOWED_LOCAL_HOSTNAMES = {
    "localhost",
    "127.0.0.1",
    "::1",
    "host.docker.internal",
    "ollama",
    "smartledger-ollama",
}


class LocalPrivacyViolationError(ValueError):
    """Raised whenever an AI endpoint violates local-first / zero-cloud privacy policy."""


def validate_local_ai_url(
    base_url: str,
    deployment_mode: str = "local",
    allow_private_lan: bool = True,
) -> str:
    cleaned = (base_url or "").strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise LocalPrivacyViolationError(
            f"Invalid local AI URL '{base_url}'. Expected http://localhost:11434 or private LAN address."
        )

    host = parsed.hostname.lower().strip("[]")

    # Always block all known public cloud AI providers regardless of deployment mode
    for blocked in BLOCKED_CLOUD_AI_HOSTS:
        if host == blocked or host.endswith(f".{blocked}"):
            raise LocalPrivacyViolationError(
                f"Cloud AI endpoint '{host}' is strictly prohibited in SmartLedger. Only local/on-premise AI runtimes are permitted."
            )

    if host in ALLOWED_LOCAL_HOSTNAMES:
        return cleaned

    # Allow internal Docker DNS single-label service names (no dots, alphanumeric/hyphen)
    if "." not in host and all(c.isalnum() or c in ("-", "_") for c in host):
        return cleaned

    # Check IP address locality (loopback or RFC-1918 private LAN)
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_loopback:
            return cleaned
        if allow_private_lan and ip.is_private:
            return cleaned
        raise LocalPrivacyViolationError(
            f"Public or non-private IP address '{host}' is blocked in SMARTLEDGER_DEPLOYMENT_MODE={deployment_mode}."
        )
    except ValueError:
        # Hostname with dots (e.g., internal .local / .lan / .corp domain vs public internet)
        if allow_private_lan and (host.endswith(".local") or host.endswith(".lan") or host.endswith(".internal")):
            return cleaned
        raise LocalPrivacyViolationError(
            f"External host '{host}' is blocked in SMARTLEDGER_DEPLOYMENT_MODE={deployment_mode}. "
            "Use localhost, a Docker service name (e.g. http://ollama:11434), or a private RFC-1918 LAN IP."
        )
