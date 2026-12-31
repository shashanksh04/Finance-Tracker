from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Literal
from datetime import date


class ColumnMapping(BaseModel):
    date: Optional[str] = None
    amount: Optional[str] = None
    description: Optional[str] = None
    type: Optional[str] = None
    category: Optional[str] = None
    account: Optional[str] = None
    merchant: Optional[str] = None
    # When a template forces every row to a single type (payroll -> income,
    # restaurant receipts -> expense), this pins it and overrides type inference.
    forced_type: Optional[str] = None


class ImportOptions(BaseModel):
    column_mapping: Optional[ColumnMapping] = None
    date_format: str = "%Y-%m-%d"
    default_account_id: Optional[str] = None
    default_account_name: Optional[str] = None
    default_category_name: Optional[str] = None
    skip_first_row: bool = True
    delimiter: str = ","
    # Whether an amount without a minus is money in or money out, for rows that
    # don't say so themselves. Amounts with a minus then mean the opposite.
    positive_amounts: Optional[Literal["income", "expense"]] = None
    create_missing_accounts: bool = False
    create_missing_categories: bool = False
    # Smart template selection (bank statement / payroll / restaurant / ...).
    bank_name: Optional[str] = None
    # Optional template the frontend explicitly picked ("payroll", "chase" ...).
    template: Optional[str] = None


class PreviewRow(BaseModel):
    row_number: int
    date: Optional[str] = None
    amount: Optional[float] = None
    description: Optional[str] = None
    type: Optional[str] = None
    category: Optional[str] = None
    account: Optional[str] = None
    merchant: Optional[str] = None
    errors: List[str] = []


class ImportPreviewResponse(BaseModel):
    total_rows: int
    valid_rows: int
    error_rows: int
    detected_mapping: Optional[ColumnMapping] = None
    columns: List[str]
    rows: List[PreviewRow]
    # What amounts without a minus look like in this file.
    positive_amounts: Literal["income", "expense"] = "expense"
    warnings: List[str] = []


class ImportResult(BaseModel):
    imported: int
    skipped: int
    errors: List[str]
    total_rows: int


class ImportColumnSuggestion(BaseModel):
    column: str
    suggested_field: str
    confidence: float
