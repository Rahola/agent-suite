"""The pipeline runner (ADR 0015): runs a declared pipeline and keeps its signed run ledger."""

__version__ = "0.1.0"

# Public API used by other packages (ADR 0020, S1): import these names from the package, not its modules.
from .approvals import describe_pending  # noqa: E402
from .behaviour import estimate  # noqa: E402
from .runner import load as load_pipeline_file, run  # noqa: E402
from .signing import SignatureError, check_key_location, verified_ledger  # noqa: E402
from .status import render as render_status  # noqa: E402

from .approvals import ApprovalError, check_pipeline_digest, confirm_budget, create as create_approval  # noqa: E402
__all__ = [
    "ApprovalError",
    "SignatureError",
    "check_key_location",
    "check_pipeline_digest",
    "confirm_budget",
    "create_approval",
    "describe_pending",
    "estimate",
    "load_pipeline_file",
    "render_status",
    "run",
    "verified_ledger",
]
