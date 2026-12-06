from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class BorrowRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    request_id: UUID
    bottle_no: str = Field(min_length=1, max_length=50)
    weight_before: Decimal = Field(gt=0, max_digits=10, decimal_places=4)
    purpose: str | None = Field(default=None, max_length=255)


class ReturnRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    loan_id: int = Field(gt=0)
    weight_after: Decimal = Field(ge=0, max_digits=10, decimal_places=4)
    is_empty: bool = False
    note: str | None = Field(default=None, max_length=255)


class LoanOut(BaseModel):
    id: int
    chemical_id: int
    chemical_name: str
    cas_no: str | None = None
    specification: str | None
    purity: str | None
    bottle_id: int
    bottle_no: str
    tare_weight: float
    borrower_id: int
    borrower_name: str
    returned_by_id: int | None
    returned_by_name: str | None
    weight_before: float
    weight_after: float | None
    quantity: float | None
    is_empty: bool
    purpose: str | None
    borrowed_at: datetime
    returned_at: datetime | None
    status: str
    stock_record_id: int | None


class LoanPage(BaseModel):
    items: list[LoanOut]
    total: int
    page: int
    size: int


class PendingLaboratoryLoan(BaseModel):
    id: int
    chemical_id: int
    chemical_name: str
    specification: str | None
    purity: str | None
    bottle_no: str
    borrower_name: str
    borrowed_at: datetime


class PendingLaboratoryLoanPage(BaseModel):
    items: list[PendingLaboratoryLoan]
    total: int
    page: int
    size: int
