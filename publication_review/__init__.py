"""Publication System author review, schema version 1.0.0."""

from .review import review
from .model import SCHEMA_PATH, validate

__all__ = ["review", "validate", "SCHEMA_PATH"]
