"""Check that inputs are numbers, in requests and in the model's household."""

import copy
import json
import math
from importlib import metadata

import pytest

if metadata.version("policyengine-uk") != "2.72.2":
    pytest.skip(
        "needs src/scottish_budget_data/requirements-modal.txt",
        allow_module_level=True,
    )

import policyengine_uk  # noqa: E402
from policyengine_uk.tax_benefit_system import system  # noqa: E402

from scottish_budget_data import (  # noqa: E402
    api,
    modal_app,
    request_inputs,
)
from scottish_budget_data.number_inputs import (  # noqa: E402
    NumberInputError,
    parse_number_text,
    read_number_inputs,
)

HOUSEHOLD = {
    "people": {
        "abc": {
            "age": {"2026": 40},
            "employment_income": {"2026": "1200", "2027": None},
            "is_disabled_for_benefits": {"2026": True},
        }
    },
    "households": {
        "home": {
            "members": ["abc"],
            "region": {"2026": "LONDON"},
            "council_tax_band": {"2026": "D"},
        }
    },
    "axes": [[{"name": "employment_income", "min": 0, "max": 9, "count": 2}]],
}

REQUEST = {
    "employment_income": 18000,
    "is_married": True,
    "partner_income": 6000,
    "children_ages": [0, 4],
    "receives_uc": True,
    "year": 2029,
}
DEPLOYED = ["/calculate", "/calculate-all", "/calculate-by-income"]
LOCAL = ["/calculate", "/calculate-variation"]
ROUTES = [("deployed", route) for route in DEPLOYED] + [
    ("local", route) for route in LOCAL
]
PLACES = [
    ("employment_income",),
    ("partner_income",),
    ("children_ages", 0),
    ("children_ages", 1),
]
# These routes draw their own range of the first adult's earnings.
OWN_EARNINGS = {"/calculate-by-income", "/calculate-variation"}
NOT_NUMBERS = ["abc", "12 apples", "1,200", "nan", "Infinity", "", ["1200"]]


def places(route):
    """Every place whose number the route gives the model."""
    return PLACES[1:] if route in OWN_EARNINGS else PLACES


def with_value(place, value):
    changed = copy.deepcopy(REQUEST)
    record = changed
    for key in place[:-1]:
        record = record[key]
    record[place[-1]] = value
    return changed


def written(place):
    """How an error names a place: `partner_income` or `children_ages[1]`."""
    return place[0] + "".join(f"[{index}]" for index in place[1:])


# Reading text


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("1200", 1200),
        (" 12.5 ", 12.5),
        ("-3", -3),
        (".5", 0.5),
        ("1e3", 1000.0),
        ("Infinity", math.inf),
        ("12." + "0" * 97, 12.0),
    ],
)
def test_parse_number_text_reads_one_written_number(text, number):
    assert parse_number_text(text) == number


@pytest.mark.parametrize(
    "text",
    ["", " ", "abc", "12 apples", "1,200", "1_000", "nan", "1e999", "1\n"]
    + ["1" * 101, "\u0661"],
)
def test_parse_number_text_refuses_other_text(text):
    assert parse_number_text(text) is None


def test_read_number_inputs_replaces_number_text_only():
    given = copy.deepcopy(HOUSEHOLD)

    result = read_number_inputs(given, system)

    expected = copy.deepcopy(HOUSEHOLD)
    expected["people"]["abc"]["employment_income"]["2026"] = 1200
    assert result == expected
    assert given == HOUSEHOLD


@pytest.mark.parametrize(
    "household",
    [
        {"people": {"you": {"age": {"2026": "abc"}}}},
        {"people": {"you": {"age": {"2025": 1, "2026": "abc"}}}},
        {"people": {"you": {"age": "abc"}}},
        {"people": {"you": {"age": {"2026": ["abc"]}}}},
        {"people": {"you": {"unknown": {"2026": "abc"}}}},
        {"people": {"region": {"age": {"2026": "abc"}}}},
        {"people": "abc"},
        {"person": {"age": {"2026": "abc"}}},
        {"age": {"2026": "abc"}},
        {"age": "abc"},
    ],
)
def test_read_number_inputs_refuses_text_wherever_it_is(household):
    with pytest.raises(NumberInputError, match="must be a number") as error:
        read_number_inputs(household, system)
    assert "abc" not in str(error.value)


@pytest.mark.parametrize(
    "value", ["person", "Earnings ($)", "3", 3, None, ["abc"], {"a": "abc"}]
)
def test_an_axis_field_the_model_does_not_read_is_left_alone(value):
    axis = {"name": "employment_income", "min": 0, "max": 9, "count": 2}
    household = {"axes": [[axis | {"target": value}]]}
    given = copy.deepcopy(household)

    assert read_number_inputs(household, system) == given
    assert household == given


@pytest.mark.parametrize("field", ["min", "max", "count", "index"])
def test_text_in_an_axis_number_field_must_write_a_number(field):
    axis = {
        "name": "employment_income",
        "period": "2026",
        "min": 0,
        "max": 9,
        "count": 2,
    }

    result = read_number_inputs({"axes": [[axis | {field: "3"}]]}, system)

    assert result == {"axes": [[axis | {field: 3}]]}
    for refused in ("abc", ["abc"], {"2026": "abc"}):
        with pytest.raises(NumberInputError) as error:
            read_number_inputs({"axes": [[axis | {field: refused}]]}, system)
        assert "abc" not in str(error.value)


# Requests. The model is a stand-in that keeps the household it is given.


@pytest.fixture
def households_given(monkeypatch):
    given = []

    def stand_in(situation):
        given.append(copy.deepcopy(situation))
        raise RuntimeError("reached the model")

    monkeypatch.setattr(policyengine_uk, "Simulation", stand_in)
    monkeypatch.setattr(api, "Simulation", stand_in)
    return given


@pytest.fixture
def post(households_given):
    clients = {
        "deployed": modal_app.flask_app.local().wsgi_application.test_client(),
        "local": api.app.test_client(),
    }

    def send(route, payload):
        server, path = route
        response = clients[server].post(path, json=payload)
        return response.status_code, response.get_json()["error"]

    return send


@pytest.mark.parametrize("route", ROUTES)
def test_number_text_reaches_the_model_as_the_number(
    route, post, households_given
):
    for place in places(route[1]):
        number = REQUEST[place[0]] if len(place) == 1 else REQUEST[place[0]][place[1]]
        for payload in (REQUEST, with_value(place, str(number))):
            assert post(route, payload) == (500, "reached the model")
        plain, from_text = households_given[-2:]
        assert json.dumps(plain) == json.dumps(from_text), place


@pytest.mark.parametrize("route", ROUTES)
def test_other_text_is_a_400_that_names_the_input(
    route, post, households_given
):
    for place in places(route[1]):
        for value in NOT_NUMBERS:
            assert post(route, with_value(place, value)) == (
                400,
                f"`{written(place)}` must be a number.",
            ), (place, value)
    assert households_given == []


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("ages", ["abc", "4", 4, None, {"4": 4}])
def test_the_ages_must_be_a_list(route, ages, post, households_given):
    assert post(route, REQUEST | {"children_ages": ages}) == (
        400,
        "`children_ages` must be a list of numbers.",
    )
    assert households_given == []


@pytest.mark.parametrize(
    "route", [r for r in ROUTES if r[1] != "/calculate-all"]
)
@pytest.mark.parametrize("year", ["abc", "2027", "", 2027.5, None, [2027], True, 27])
def test_the_year_must_be_a_whole_number(route, year, post, households_given):
    assert post(route, REQUEST | {"year": year}) == (
        400,
        "`year` must be a four-digit whole number without quotes, such as 2027.",
    )
    assert households_given == []


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("body", ["abc", "", 3, None, [REQUEST]])
def test_the_request_must_be_an_object(route, body, post, households_given):
    assert post(route, body) == (400, "The request must be a JSON object.")
    assert households_given == []


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("value", [math.nan, math.inf, 10**400])
def test_a_number_must_be_finite(route, value, post, households_given):
    status, error = post(route, REQUEST | {"partner_income": value})

    assert (status, error) == (400, "`partner_income` must be a number.")
    assert households_given == []


@pytest.mark.parametrize("route", ROUTES)
def test_a_single_adult_partner_income_is_not_read(route, post, households_given):
    payload = REQUEST | {"is_married": False, "partner_income": "abc"}

    assert post(route, payload) == (500, "reached the model")
    assert "abc" not in json.dumps(households_given)


@pytest.mark.parametrize("route", ROUTES)
def test_the_model_gets_no_text_where_a_number_belongs(
    route, households_given, monkeypatch, request
):
    """The last check, for text that the reading of a request lets through."""
    monkeypatch.setattr(request_inputs, "read_ages", lambda inputs: ["abc"])
    monkeypatch.setattr(api, "read_ages", lambda inputs: ["abc"])

    status, error = request.getfixturevalue("post")(route, REQUEST)

    assert status == 400
    assert "must be a number" in error
    assert households_given == []
