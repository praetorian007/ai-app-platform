"""Common schema definitions shared across the API: errors, pagination, record versions and decimal values."""

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, Field, GetCoreSchemaHandler, GetJsonSchemaHandler
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import PydanticCustomError, core_schema


class ErrorDetail(BaseModel):
    """Detail about a specific validation error."""

    field: str = Field(..., description="Field that failed validation")
    issue: str = Field(..., description="Description of the validation issue")


class ErrorResponse(BaseModel):
    """Standard error response shape per API spec."""

    code: str = Field(..., description="Machine-readable error code")
    message: str = Field(..., description="Human-readable error description")
    details: list[ErrorDetail] = Field(
        default=[],
        description="Field-level validation errors",
    )
    correlation_id: str | None = Field(
        default=None,
        description="Request correlation ID",
    )
    request_id: str | None = Field(
        default=None,
        description="Unique request identifier",
    )


class ErrorWrapper(BaseModel):
    """Wrapper for error responses."""

    error: ErrorResponse


class PaginationMeta(BaseModel):
    """Pagination metadata for list responses."""

    limit: int = Field(..., description="Results per page")
    has_more: bool = Field(..., description="Whether more results are available")
    next_cursor: str | None = Field(
        default=None,
        description="Cursor for next page of results",
    )


class PaginatedResponse[T](BaseModel):
    """Generic paginated response wrapper."""

    data: list[T] = Field(..., description="List of items")
    pagination: PaginationMeta = Field(..., description="Pagination metadata")


# PostgreSQL's INTEGER, which holds a record's `version` column (the template's 30-data-model.md).
VERSION_MAXIMUM = 2**31 - 1

# The version of a record a change was made from (the template's AR-21), as a request gives it: a JSON
# whole number alone. A plain `int` would read the text "2" or the number 2.0 as 2, where the template's
# 21-api.md (Validation) refuses a value of another type (AR-32).
Version = Annotated[
    int,
    Field(strict=True, ge=1, le=VERSION_MAXIMUM, description="The version of the record the change was made from"),
]


@dataclass(frozen=True)
class DecimalString:
    """A decimal value that travels in JSON as a string, so no digit is lost to a float.

    FastAPI reads a JSON number as a float before Pydantic sees it, which cuts a decimal to about
    17 significant digits without an error. This type therefore accepts only a string holding a
    decimal number, such as `"7.25"`, and refuses a JSON number, so a client is told rather than
    losing digits (the template's 21-api.md, Decimal values). Responses write the value as a string
    without an exponent, and the OpenAPI document describes it as a string with a decimal pattern.

    Every field states its digits, its decimal places and a lower and an upper bound:

        reading_value: Annotated[
            Decimal, DecimalString(max_digits=22, decimal_places=10, gt=Decimal(-10**12), lt=Decimal(10**12))
        ]
    """

    max_digits: int
    decimal_places: int
    ge: Decimal | None = None
    gt: Decimal | None = None
    le: Decimal | None = None
    lt: Decimal | None = None

    def __post_init__(self) -> None:
        """Refuse a definition without digits, places or both bounds."""
        if not 0 <= self.decimal_places <= self.max_digits or self.max_digits < 1:
            raise ValueError("decimal_places must be from 0 to max_digits, and max_digits at least 1")
        if (self.ge is None) == (self.gt is None):
            raise ValueError("Give exactly one lower bound, ge or gt")
        if (self.le is None) == (self.lt is None):
            raise ValueError("Give exactly one upper bound, le or lt")

    @property
    def pattern(self) -> str:
        """The regular expression a value's text matches: no exponent, sign only for negatives."""
        whole_digits = self.max_digits - self.decimal_places
        whole = rf"(0|[1-9]\d{{0,{whole_digits - 1}}})" if whole_digits else "0"
        fraction = rf"(\.\d{{1,{self.decimal_places}}})?" if self.decimal_places else ""
        return rf"^-?{whole}{fraction}$"

    def _from_text(self, value: Any) -> Any:
        """Pass a Decimal made in code, check a string's form, and refuse anything else."""
        if isinstance(value, Decimal):
            return value
        if not isinstance(value, str):
            raise PydanticCustomError(
                "decimal_string_type",
                'Must be a decimal number written as a string, such as "7.25"',
            )
        if not re.fullmatch(self.pattern, value):
            raise PydanticCustomError(
                "decimal_string_format",
                "Must be a decimal number with at most {whole} digits before the point and {places} after it",
                {"whole": self.max_digits - self.decimal_places, "places": self.decimal_places},
            )
        return value

    def __get_pydantic_core_schema__(self, source: Any, handler: GetCoreSchemaHandler) -> core_schema.CoreSchema:
        """Check the form, then the digits, places and bounds as a Decimal; write it as plain text."""
        decimal = core_schema.decimal_schema(
            max_digits=self.max_digits,
            decimal_places=self.decimal_places,
            ge=self.ge,
            gt=self.gt,
            le=self.le,
            lt=self.lt,
            allow_inf_nan=False,
        )
        return core_schema.no_info_before_validator_function(
            self._from_text,
            decimal,
            serialization=core_schema.plain_serializer_function_ser_schema(
                _decimal_text, return_schema=core_schema.str_schema(), when_used="json"
            ),
        )

    def __get_pydantic_json_schema__(
        self, schema: core_schema.CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        """A string with the decimal format and pattern, so generated clients never use a float."""
        return {"type": "string", "format": "decimal", "pattern": self.pattern}


def _decimal_text(value: Decimal) -> str:
    """The value as plain decimal text, never in exponent form."""
    return format(value, "f")
