"""Model adapters behind agent_spec.ModelProvider. Depends only on agent_spec."""

from .check import CheckResult, check
from .config import Price, Profile, cost_eur, load_profiles, price_of, profile_of, resolve
from .errors import ProviderError

__version__ = "0.1.0"

# Public API used by other packages (ADR 0020, S1): import these names from the package, not its modules.
from .cli_bridge import CliBackend  # noqa: E402
from .config import build as build_model, find_config, split_ref  # noqa: E402
from .prompted import PromptedToolsModel  # noqa: E402

__all__ = [
    "CheckResult",
    "CliBackend",
    "Price",
    "Profile",
    "PromptedToolsModel",
    "ProviderError",
    "build_model",
    "check",
    "cost_eur",
    "find_config",
    "load_profiles",
    "price_of",
    "profile_of",
    "resolve",
    "split_ref",
]
