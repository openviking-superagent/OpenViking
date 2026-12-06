# Copyright (c) 2026 Beijing Volcano Engine Technology Co., Ltd.
# SPDX-License-Identifier: AGPL-3.0
"""Embedded gateway configuration retained as an inert compatibility section.

The gateway product lived in ``openviking_gateway``; this core-only build keeps
the config field so existing ``ov.conf`` files still validate, but the gateway
itself is not part of the package.
"""

from __future__ import annotations

from typing import ClassVar, Set

from pydantic import BaseModel, ConfigDict


class EmbeddedGatewayConfig(BaseModel):
    """Inert gateway section: unknown keys are accepted and ignored."""

    model_config = ConfigDict(extra="allow")

    enabled: bool = False
    removed_fields: ClassVar[Set[str]] = set()


__all__ = ["EmbeddedGatewayConfig"]
