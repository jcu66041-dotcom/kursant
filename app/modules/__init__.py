"""Functional modules package.

Each subpackage exposes a ``module`` attribute holding its :class:`BaseModule`
instance. ``ModuleRegistry.discover`` imports them automatically at boot.
"""

from app.modules._stub import StubModule

__all__ = ["StubModule"]
