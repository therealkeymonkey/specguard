"""specguard: contracts, locked examples and degenerate-implementation checks
for AI-written Python code."""

from .contracts import (
    ContractViolation,
    PostconditionError,
    PreconditionError,
    ensures,
    prop,
    requires,
    set_runtime_checks,
    spec,
)
from .degenerate import register_standin
from . import props

__version__ = "0.1.0"

__all__ = [
    "spec", "requires", "ensures", "prop", "props",
    "set_runtime_checks", "register_standin",
    "ContractViolation", "PreconditionError", "PostconditionError",
    "__version__",
]
