"""Validated point-transfer form boundary."""

from typing import Annotated, ClassVar, Final

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.features.accounts.schemas import Username

MAX_TRANSFER_AMOUNT: Final = 2_147_483_647

Memo = Annotated[str, Field(max_length=200), AfterValidator(str.strip)]


class TransferCommand(BaseModel):
    """Immutable command containing only recipient, amount, and memo."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        frozen=True,
        strict=True,
        extra="forbid",
    )

    recipient_username: Username
    amount: Annotated[int, Field(gt=0, le=MAX_TRANSFER_AMOUNT)]
    memo: Memo = ""
