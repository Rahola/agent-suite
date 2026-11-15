"""Profiles: how to reach a model. Model references look like ``profile:model``.

Built-in profiles cover the common cases; a YAML file adds or overrides them.
Secrets never live in a profile: it names the environment variable to read.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from agent_spec import ModelProvider

from .errors import ProviderError

CONFIG_ENV = "AGENT_SUITE_PROVIDERS"
DEFAULT_CONFIG = "providers.yaml"
OLLAMA_ENV = "OLLAMA_HOST"  # Ollama's own variable: where the server listens, e.g. ollama:11434


def ollama_base_url() -> str:
    """The built-in ollama profile's URL; OLLAMA_HOST moves it, e.g. to another container."""
    host = os.environ.get(OLLAMA_ENV, "").strip().rstrip("/")
    if not host:
        return "http://localhost:11434/v1"
    if "://" not in host:
        host = "http://" + host
    if host.count(":") < 2:  # no port given
        host += ":11434"
    return host + "/v1"


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["anthropic", "openai-compatible", "cli"]
    access: Literal["api", "local", "subscription"] = "api"  # how it is paid for; shown in reports
    description: str = ""
    default_model: str | None = None
    tiers: dict[Literal["fast", "balanced", "frontier"], str] = {}
    tool_mode: Literal["native", "prompted"] = "native"
    timeout_s: float = 300.0

    # openai-compatible
    base_url: str | None = None
    api_key_env: str | None = None
    headers: dict[str, str] = {}
    params: dict[str, Any] = {}  # extra request fields, e.g. temperature or max_tokens

    # anthropic
    max_output_tokens: int = 16000
    effort: Literal["low", "medium", "high", "xhigh", "max"] | None = None
    refusal_fallback: bool = False

    # cli
    command: list[str] = []
    output: Literal["text", "claude-json"] = "text"
    unset_env: list[str] = []

    @model_validator(mode="after")
    def _check(self) -> "Profile":
        if self.kind == "openai-compatible" and not self.base_url:
            raise ValueError("openai-compatible profiles need base_url")
        if self.kind == "cli":
            if not self.command:
                raise ValueError("cli profiles need command")
            self.tool_mode = "prompted"
        if self.kind == "anthropic" and self.tool_mode != "native":
            raise ValueError("anthropic profiles only support native tool calling")
        return self


BUILTIN: dict[str, dict[str, Any]] = {
    "anthropic": {
        "kind": "anthropic",
        "description": "Claude API (API key or `ant auth login`)",
        "tiers": {"fast": "claude-haiku-5-5", "balanced": "claude-sonnet-5-5", "frontier": "claude-opus-5-5"},
    },
    "openai": {
        "kind": "openai-compatible",
        "description": "OpenAI API",
        "base_url": "https://api.openai.com/v1",
        "api_key_env": "OPENAI_API_KEY",
    },
    "mistral": {
        "kind": "openai-compatible",
        "description": "Mistral API (La Plateforme)",
        "base_url": "https://api.mistral.ai/v1",
        "api_key_env": "MISTRAL_API_KEY",
        "tiers": {"fast": "mistral-small-latest", "balanced": "mistral-medium-latest", "frontier": "mistral-large-latest"},
    },
    "ollama": {
        "kind": "openai-compatible",
        "access": "local",
        "description": "Local Ollama server",
        "base_url": "http://localhost:11434/v1",
    },
    "claude-cli": {
        "kind": "cli",
        "access": "subscription",
        "description": "Claude subscription through the Claude Code CLI (`claude` logged in)",
        "command": [
            "claude", "-p", "--output-format", "json", "--tools", "", "--no-session-persistence",
            "--disable-slash-commands", "--model", "{model}", "--system-prompt", "{system}",
        ],
        "output": "claude-json",
        # With an API key in the environment the CLI would bill the key, not the subscription.
        "unset_env": ["ANTHROPIC_API_KEY"],
        "tiers": {"fast": "haiku", "balanced": "sonnet", "frontier": "opus"},
    },
}


def find_config(path: str | Path | None = None) -> Path | None:
    candidate = path or os.environ.get(CONFIG_ENV)
    if candidate:
        if not Path(candidate).is_file():
            raise ProviderError(f"provider config not found: {candidate}")
        return Path(candidate)
    return Path(DEFAULT_CONFIG) if Path(DEFAULT_CONFIG).is_file() else None


def load_profiles(path: str | Path | None = None) -> dict[str, Profile]:
    """Built-ins, then the config file on top. A file entry merges into a built-in of the same name."""
    raw = {name: dict(values) for name, values in BUILTIN.items()}
    raw["ollama"]["base_url"] = ollama_base_url()
    config = find_config(path)
    if config:
        data = yaml.safe_load(config.read_text(encoding="utf-8")) or {}
        entries = data.get("profiles") if isinstance(data, dict) else None
        if not isinstance(entries, dict):
            raise ProviderError(f"{config}: expected a top-level 'profiles' mapping")
        for name, values in entries.items():
            raw[name] = {**raw.get(name, {}), **(values or {})}
    try:
        return {name: Profile.model_validate(values) for name, values in raw.items()}
    except ValidationError as exc:
        raise ProviderError(f"invalid provider profile: {exc}") from exc


def resolve(ref: str, *, tier: str | None = None, config: str | Path | None = None) -> ModelProvider:
    """Build a model from ``profile:model``, or from ``profile`` alone using the tier or default model."""
    profile_name, _, model = ref.partition(":")
    profiles = load_profiles(config)
    profile = profiles.get(profile_name)
    if profile is None:
        raise ProviderError(f"unknown provider profile {profile_name!r}; known: {', '.join(sorted(profiles))}")
    model = model or profile.tiers.get(tier or "") or profile.default_model or ""
    if not model:
        raise ProviderError(
            f"{profile_name!r} has no model for tier {tier!r}; write the reference as {profile_name}:<model>"
        )
    return build(profile, model, name=f"{profile_name}:{model}")


def build(profile: Profile, model: str, name: str = "") -> ModelProvider:
    from .prompted import PromptedToolsModel

    if profile.kind == "anthropic":
        from .anthropic_api import AnthropicModel

        return AnthropicModel(
            model,
            max_output_tokens=profile.max_output_tokens,
            effort=profile.effort,
            refusal_fallback=profile.refusal_fallback,
            timeout_s=profile.timeout_s,
            name=name,
        )
    if profile.kind == "openai-compatible":
        from .openai_compat import OpenAICompatModel

        native = OpenAICompatModel(
            model,
            profile.base_url,
            api_key_env=profile.api_key_env,
            headers=profile.headers,
            params=profile.params,
            timeout_s=profile.timeout_s,
            name=name,
        )
        return PromptedToolsModel(native, name=name) if profile.tool_mode == "prompted" else native

    from .cli_bridge import CliBackend

    backend = CliBackend(
        profile.command, model, output=profile.output, unset_env=profile.unset_env, timeout_s=profile.timeout_s, name=name
    )
    return PromptedToolsModel(backend, name=name)
