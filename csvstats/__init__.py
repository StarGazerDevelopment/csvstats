"""Zero-dependency CSV/TSV profiler (stdlib only)."""
from .profile import (  # noqa: F401
    infer_type,
    profile_path,
    profile_rows,
    quantile,
)

__version__ = "1.0.0"
