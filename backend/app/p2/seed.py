"""Phase 2 seed entry point (fictional data only)."""
from .seed_group import seed_group


def seed_phase2(s):
    seed_group(s)
    s.flush()
    try:
        from .seed_modules import seed_modules
    except ImportError:  # modules added incrementally
        seed_modules = None
    if seed_modules:
        seed_modules(s)
    s.flush()
