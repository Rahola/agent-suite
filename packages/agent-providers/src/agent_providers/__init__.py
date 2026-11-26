"""Model adapters behind agent_spec.ModelProvider. Depends only on agent_spec."""

from .check import CheckResult, check
from .config import Price, Profile, cost_eur, load_profiles, price_of, profile_of, resolve
from .errors import ProviderError

__version__ = "0.1.0"

__all__ = ["CheckResult", "Price", "Profile", "ProviderError", "check", "cost_eur", "load_profiles", "price_of",
           "profile_of", "resolve"]
