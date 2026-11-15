"""Agent factory: spec -> tested bundle -> container image. Deployment is a later stage."""

from .build import FactoryError, build_bundle
from .image import write_image_context

__version__ = "0.1.0"

__all__ = ["FactoryError", "build_bundle", "write_image_context"]
