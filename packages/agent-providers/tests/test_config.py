import pytest

from agent_providers import ProviderError, load_profiles, resolve
from agent_providers.anthropic_api import AnthropicModel
from agent_providers.cli_bridge import CliBackend
from agent_providers.openai_compat import OpenAICompatModel
from agent_providers.prompted import PromptedToolsModel


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("AGENT_SUITE_PROVIDERS", raising=False)
    monkeypatch.delenv("OLLAMA_HOST", raising=False)


def test_builtin_profiles_cover_api_local_and_subscription():
    profiles = load_profiles()
    assert {p.access for p in profiles.values()} == {"api", "local", "subscription"}
    assert profiles["ollama"].api_key_env is None
    assert profiles["claude-cli"].tool_mode == "prompted"


def test_resolve_each_kind():
    assert isinstance(resolve("anthropic:claude-opus-5-5"), AnthropicModel)
    mistral = resolve("mistral:mistral-small-latest")
    assert isinstance(mistral, OpenAICompatModel) and mistral.url == "https://api.mistral.ai/v1/chat/completions"
    ollama = resolve("ollama:llama3.2:3b")
    assert ollama.model == "llama3.2:3b" and ollama.name == "ollama:llama3.2:3b"
    cli = resolve("claude-cli:sonnet")
    assert isinstance(cli, PromptedToolsModel) and isinstance(cli.backend, CliBackend)


def test_tier_resolution():
    assert resolve("anthropic", tier="fast").model == "claude-haiku-5-5"
    with pytest.raises(ProviderError, match="openai:<model>"):
        resolve("openai", tier="fast")
    with pytest.raises(ProviderError, match="unknown provider profile"):
        resolve("nope:x")


def test_config_file_adds_and_overrides(tmp_path):
    (tmp_path / "providers.yaml").write_text(
        """
profiles:
  ollama:
    base_url: http://gpu-box:11434/v1
    tool_mode: prompted
  azure:
    kind: openai-compatible
    base_url: https://example.invalid/v1
    api_key_env: AZURE_KEY
    default_model: my-deployment
"""
    )
    profiles = load_profiles()
    assert profiles["ollama"].base_url == "http://gpu-box:11434/v1" and profiles["ollama"].access == "local"
    assert isinstance(resolve("ollama:qwen"), PromptedToolsModel)
    assert resolve("azure").model == "my-deployment"


def test_explicit_path_and_env(tmp_path, monkeypatch):
    path = tmp_path / "elsewhere.yaml"
    path.write_text("profiles:\n  local2:\n    kind: openai-compatible\n    base_url: http://x/v1\n")
    assert "local2" in load_profiles(path)
    monkeypatch.setenv("AGENT_SUITE_PROVIDERS", str(path))
    assert "local2" in load_profiles()
    with pytest.raises(ProviderError, match="not found"):
        load_profiles(tmp_path / "missing.yaml")


@pytest.mark.parametrize(
    "body, message",
    [
        ("profiles:\n  x:\n    kind: openai-compatible\n", "base_url"),
        ("profiles:\n  x:\n    kind: cli\n", "command"),
        ("profiles:\n  x:\n    kind: anthropic\n    api_key: sk-123\n", "api_key"),
        ("- nope\n", "top-level 'profiles'"),
    ],
)
def test_invalid_config(tmp_path, body, message):
    (tmp_path / "providers.yaml").write_text(body)
    with pytest.raises(ProviderError, match=message):
        load_profiles()


@pytest.mark.parametrize("host, url", [
    ("", "http://localhost:11434/v1"),
    ("ollama:11434", "http://ollama:11434/v1"),
    ("ollama", "http://ollama:11434/v1"),
    ("https://gpu.internal:8443/", "https://gpu.internal:8443/v1"),
])
def test_ollama_host_moves_the_builtin_profile(monkeypatch, host, url):
    monkeypatch.setenv("OLLAMA_HOST", host)
    assert load_profiles()["ollama"].base_url == url


def test_config_file_still_wins_over_ollama_host(tmp_path, monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "ollama:11434")
    (tmp_path / "providers.yaml").write_text("profiles:\n  ollama:\n    base_url: http://other:1/v1\n")
    assert load_profiles()["ollama"].base_url == "http://other:1/v1"


def test_prices_load_and_profile_of_resolves_without_building(tmp_path):
    from agent_providers import cost_eur, price_of, profile_of

    (tmp_path / "providers.yaml").write_text(
        "profiles:\n  gw:\n    kind: openai-compatible\n    base_url: https://llm.example.com/v1\n"
        "    default_model: my-model\n"
        "    prices:\n      my-model: {input: 0.40, output: 2.00}\n      other: {input: 1, output: 3}\n"
    )
    profile, model = profile_of("gw", config=tmp_path / "providers.yaml")
    assert (profile.access, model) == ("api", "my-model")
    assert price_of(profile, "my-model") == price_of(profile, "my-model")
    assert (price_of(profile, "my-model").input, price_of(profile, "my-model").output) == (0.40, 2.00)
    assert price_of(profile, "unknown-model") is None
    assert cost_eur(profile, "my-model", 1_000_000, 500_000) == pytest.approx(0.40 + 2.00 * 0.5)
    assert cost_eur(profile, "unknown-model", 10, 10) is None


def test_cost_is_none_for_subscription_and_local():
    from agent_providers import cost_eur, load_profiles, price_of

    profiles = load_profiles()
    assert price_of(profiles["claude-cli"], "sonnet") is None  # subscription: never counted in EUR
    assert price_of(profiles["ollama"], "llama3.2") is None  # local
    assert cost_eur(profiles["claude-cli"], "sonnet", 1_000_000, 1_000_000) is None
    assert cost_eur(profiles["ollama"], "llama3.2", 1_000_000, 1_000_000) is None


@pytest.mark.parametrize("body, message", [
    ("profiles:\n  x:\n    kind: openai-compatible\n    base_url: https://x/v1\n    prices:\n      m: {input: -1, output: 2}\n", "greater than or equal to 0"),
    ("profiles:\n  x:\n    kind: openai-compatible\n    base_url: https://x/v1\n    prices:\n      m: {input: 1}\n", "output"),
    ("profiles:\n  x:\n    kind: openai-compatible\n    base_url: https://x/v1\n    prices:\n      m: {input: 1, output: 2, bogus: 3}\n", "bogus"),
    ("profiles:\n  x:\n    kind: openai-compatible\n    base_url: https://x/v1\n    prices:\n      m: five\n", "prices"),
    ("profiles:\n  x:\n    kind: openai-compatible\n    base_url: https://x/v1\n    access: subscription\n    prices:\n      m: {input: 1, output: 2}\n", "access: api"),
    ("profiles:\n  x:\n    kind: openai-compatible\n    base_url: https://x/v1\n    access: local\n    prices:\n      m: {input: 1, output: 2}\n", "access: api"),
])
def test_invalid_prices(tmp_path, body, message):
    (tmp_path / "providers.yaml").write_text(body)
    with pytest.raises(ProviderError, match=message):
        load_profiles()


def test_split_ref_is_the_one_place_a_reference_is_taken_apart():
    from agent_providers.config import split_ref

    assert split_ref("mistral:mistral-medium-latest") == ("mistral", "mistral-medium-latest")
    assert split_ref("ollama") == ("ollama", "")
    assert split_ref("gw:org/model:v2") == ("gw", "org/model:v2")  # only the first colon separates
