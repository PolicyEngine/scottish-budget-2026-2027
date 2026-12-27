"""Tests of the household calculator, on the versions it is deployed with."""

import importlib
import os
import sys
from importlib import metadata

import pytest

if metadata.version("policyengine-uk") != "2.72.2":
    pytest.skip(
        "needs src/scottish_budget_data/requirements-modal.txt",
        allow_module_level=True,
    )

from policyengine_core.parameters import parameter_node  # noqa: E402

from scottish_budget_data import api, modal_app  # noqa: E402

FAMILY = {
    "employment_income": 18_000,
    "is_married": True,
    "partner_income": 6_000,
    "children_ages": [0, 4],
    "receives_uc": True,
}


@pytest.fixture(scope="module", params=["deployed", "local"])
def client(request):
    """Each server on a machine that lists files in reverse name order.

    In that order, policyengine-core 3.23.3 leaves benefits without uprating.
    """
    listdir = os.listdir

    def in_reverse_order(path="."):
        return sorted(listdir(path), reverse=True)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(os, "listdir", in_reverse_order)
        # Undo the ordering that importing the servers put in place.
        patch.setattr(parameter_node, "os", os)
        patch.delitem(
            sys.modules, "scottish_budget_data.parameter_order", raising=False
        )
        if request.param == "deployed":
            yield modal_app.flask_app.local().wsgi_application.test_client()
        else:
            yield importlib.reload(api).app.test_client()


@pytest.mark.parametrize(
    ("year", "net_income"),
    [(2026, 34_886.64), (2027, 35_479.78), (2029, 36_799.93)],
)
def test_benefits_are_uprated_in_any_file_order(client, year, net_income):
    response = client.post("/calculate", json=FAMILY | {"year": year})

    assert response.status_code == 200
    assert response.get_json()["baseline_net_income"] == pytest.approx(
        net_income, abs=0.05
    )
