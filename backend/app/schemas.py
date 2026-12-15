from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Intake(Contract):
    source_id: str = Field(min_length=1, max_length=180)
    order_code: str = Field(min_length=1, max_length=40)
    subject: str = Field(min_length=1, max_length=120)
    sender: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=8000)


Qty = Annotated[int, Field(strict=True, ge=0, le=99999)]
Sku = Annotated[str, StringConstraints(min_length=1, max_length=40)]


class Line(Contract):
    sku: Sku
    qty: Qty
    quote: str = Field(min_length=1, max_length=500)


class Delivery(Contract):
    due: date
    quote: str = Field(min_length=1, max_length=500)


class Extraction(Contract):
    lines: list[Line] = Field(max_length=30)
    delivery: Delivery | None
    uncertainty: str | None = Field(max_length=500)


class Review(Contract):
    attempt: int = Field(strict=True, ge=0)
    action: Literal['approve', 'reject']
    version: int = Field(strict=True, ge=1)
    quantities: dict[Sku, Qty] = Field(default_factory=dict, max_length=30)
    due: date | None = None
    note: str = Field(default='', max_length=500)
    acknowledge: bool = Field(default=False, strict=True)


class Rebase(Contract):
    version: int = Field(strict=True, ge=1)
    current: int = Field(strict=True, ge=1)
