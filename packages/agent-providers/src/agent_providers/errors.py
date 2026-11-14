class ProviderError(RuntimeError):
    """A model call failed for a reason the user can act on (auth, network, bad model, config)."""
