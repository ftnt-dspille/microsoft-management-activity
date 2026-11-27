"""Typed output models for the Office 365 Management Activity API.

``OPERATION_MODELS`` is the models-contract mapping (see README): operation
name to its output model. Every operation here has no input model, so each
value is a bare pydantic model. ``load_operation_models`` reads this package
by path, so keep the export in this file.
"""
from .microsoft_management_activity import OPERATION_MODELS

__all__ = ["OPERATION_MODELS"]
