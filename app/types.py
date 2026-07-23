"""Semantic identifiers shared by persistence and feature layers."""

from typing import NewType

UserId = NewType("UserId", int)
ProductId = NewType("ProductId", int)
MessageId = NewType("MessageId", int)
TransferId = NewType("TransferId", int)
ReportId = NewType("ReportId", int)
