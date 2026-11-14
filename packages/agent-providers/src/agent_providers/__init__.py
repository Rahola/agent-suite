"""Model adapters behind agent_spec.ModelProvider. Depends only on agent_spec."""

from .check import CheckResult, check
from .config import Profile, load_profiles, resolve
from .errors import ProviderError

__version__ = "0.1.0"

__all__ = ["CheckResult", "Profile", "ProviderError", "check", "load_profiles", "resolve"]
