"""Read the numbers in a household request."""

import math

from scottish_budget_data.number_inputs import NumberInputError, parse_number_text


def read_number(value, name: str) -> int | float:
    """Read a request's number, or number text such as "1200"."""
    number = parse_number_text(value) if isinstance(value, str) else value
    try:
        if isinstance(number, (int, float)) and math.isfinite(number):
            return number
    except OverflowError:  # an integer too large to be a float
        pass
    raise NumberInputError(f"`{name}` must be a number.")


def read_body(body) -> dict:
    """Read the request's JSON, which must be an object."""
    if not isinstance(body, dict):
        raise NumberInputError("The request must be a JSON object.")
    return body


def read_year(inputs: dict, default: int) -> int:
    """Read the request's year."""
    year = inputs.get("year", default)
    if type(year) is not int or not 1000 <= year <= 9999:
        raise NumberInputError(
            "`year` must be a four-digit whole number without quotes, such as 2027."
        )
    return year


def read_ages(inputs: dict) -> list:
    """Read the ages of the request's children. A null age stays null."""
    ages = inputs.get("children_ages", [])
    if not isinstance(ages, list):
        raise NumberInputError("`children_ages` must be a list of numbers.")
    return [
        read_optional_number(age, f"children_ages[{index}]")
        for index, age in enumerate(ages)
    ]


def read_optional_number(value, name: str) -> int | float | None:
    """Read a number the model gives its own default when it is null."""
    return None if value is None else read_number(value, name)
