# Compatibility shim for package build
# Re‑export the inner implementation located at ``hygiene/hygiene``
from pathlib import Path

# Extend the package search path so that ``import hygiene`` resolves to the inner module.
# Extend the package search path so that ``import hygiene`` resolves to the inner module.
__path__ = __path__ + [str(Path(__file__).parents[2] / "hygiene")]
