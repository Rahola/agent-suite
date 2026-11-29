"""Agent factory: spec -> tested bundle -> container image. Deployment is a later stage."""

from .build import FactoryError, build_bundle
from .image import write_image_context

__version__ = "0.1.0"

# Public API used by other packages (ADR 0020, S1): import these names from the package, not its modules.
from .attest import PAYLOAD_TYPE as ATTESTATION_PAYLOAD_TYPE, check_release, keygen, keyid, load_private_key, load_public_key, release_record, sign_envelope, verify_envelope  # noqa: E402
from .build import BudgetExhausted, behaviour_case_count  # noqa: E402
from .farm import approver_env  # noqa: E402
from .ledger import LedgerSignatureError, PAYLOAD_TYPE as LEDGER_PAYLOAD_TYPE, POINTER_FILE, PUBLIC_KEY_FILE, SIGNATURE_FILE, verified_ledger  # noqa: E402
from .package import verify_package, write_package  # noqa: E402

from .registry import entries as registry_entries  # noqa: E402
__all__ = [
    "ATTESTATION_PAYLOAD_TYPE",
    "BudgetExhausted",
    "FactoryError",
    "LEDGER_PAYLOAD_TYPE",
    "LedgerSignatureError",
    "POINTER_FILE",
    "PUBLIC_KEY_FILE",
    "SIGNATURE_FILE",
    "approver_env",
    "behaviour_case_count",
    "build_bundle",
    "check_release",
    "keygen",
    "keyid",
    "load_private_key",
    "load_public_key",
    "registry_entries",
    "release_record",
    "sign_envelope",
    "verified_ledger",
    "verify_envelope",
    "verify_package",
    "write_image_context",
    "write_package",
]
