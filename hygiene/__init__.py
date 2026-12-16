# This top‑level package is a thin shim that points to the actual implementation
# located in the subdirectory ``hygiene`` (i.e. ``hygiene/hygiene``).
# By extending ``__path__`` we make ``import hygiene.config`` etc. resolve to the
# modules inside the inner package without having to reinstall the project.

from pathlib import Path

# Append the inner implementation directory to the package search path.
__path__ = __path__ + [str(Path(__file__).parent / "hygiene")]
