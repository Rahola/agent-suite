"""Agent factory: spec -> tested bundle -> container image. Deployment is a later stage."""

from .build import FactoryError, build_bundle
from .image import write_image_context

__version__ = "0.1.0"

# Public API used by other packages (ADR 0020, S1): import these names from the package, not its modules.
from .attest import PAYLOAD_TYPE as ATTESTATION_PAYLOAD_TYPE, check_release, release_record, use_docker, docker_runner  # noqa: E402
from .signing import keygen, keyid, load_private_key, load_public_key, sign_envelope, verify_envelope  # noqa: E402
from .build import BudgetExhausted, behaviour_case_count  # noqa: E402
from .ledger import LedgerSignatureError, PAYLOAD_TYPE as LEDGER_PAYLOAD_TYPE, POINTER_FILE, PUBLIC_KEY_FILE, SIGNATURE_FILE, verified_ledger  # noqa: E402
from .package import verify_package, write_package  # noqa: E402
from .deploy import FARM as FARM_TARGET, LOCAL as LOCAL_TARGETS, describe_deployment, smoke  # noqa: E402
from .targets.cloudrun import hcl, terraform_module  # noqa: E402
from .targets.compose import HEALTHCHECK as COMPOSE_HEALTHCHECK, LOCKED as COMPOSE_LOCKED  # noqa: E402


def __getattr__(name: str):
    """``registry_entries`` moved to agent-ops (ADR 0020, S5a); re-exported here until the CLI moves (S5d).

    Imported on first use, not at import time: agent-ops imports the factory, so an eager import would be a cycle.
    """
    if name == "registry_entries":
        from agent_ops import registry_entries

        return registry_entries
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "ATTESTATION_PAYLOAD_TYPE",
    "BudgetExhausted",
    "COMPOSE_HEALTHCHECK",
    "COMPOSE_LOCKED",
    "FARM_TARGET",
    "FactoryError",
    "LEDGER_PAYLOAD_TYPE",
    "LOCAL_TARGETS",
    "LedgerSignatureError",
    "POINTER_FILE",
    "PUBLIC_KEY_FILE",
    "SIGNATURE_FILE",
    "behaviour_case_count",
    "build_bundle",
    "check_release",
    "describe_deployment",
    "docker_runner",
    "hcl",
    "keygen",
    "keyid",
    "load_private_key",
    "load_public_key",
    "registry_entries",
    "release_record",
    "sign_envelope",
    "smoke",
    "terraform_module",
    "use_docker",
    "verified_ledger",
    "verify_envelope",
    "verify_package",
    "write_image_context",
    "write_package",
]
