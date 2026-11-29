"""OpenGov integration for Field 23 deliberation discovery."""

from __future__ import annotations

from typing import Any


def suggest_deliberations_from_header(**kwargs: Any) -> dict[str, Any]:
    from app.features.field_23.services.opengov.suggest import (
        suggest_deliberations_from_header as _impl,
    )

    return _impl(**kwargs)


__all__ = ["suggest_deliberations_from_header"]
