"""CSV import API schemas."""

from pydantic import BaseModel, Field

MAX_CSV_BYTES = 262_144
MAX_CSV_ROWS = 500


class ImportRequest(BaseModel):
    csv_text: str = Field(min_length=1, max_length=MAX_CSV_BYTES)
    dry_run: bool = True


class ImportRowError(BaseModel):
    row: int
    message: str


class ImportResult(BaseModel):
    total_rows: int
    created: int
    dry_run: bool
    errors: list[ImportRowError]
