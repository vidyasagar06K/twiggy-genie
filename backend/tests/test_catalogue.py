from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from backend.app.main import app

from backend.app.services.eta import (
    haversine_km,
    delivery_eta_minutes
)

from backend.app.guardrails.commerce import diet_allows


client = TestClient(app)


def get_eval_headers(
    diet="veg",
    city="Bengaluru",
    budget=500,
    allergens=None
):

    response = client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "city": city,
            "budget": budget,
            "allergens": allergens or []
        }
    )

    assert response.status_code == 200

    return {
        "Authorization": f"Bearer {response.json()['token']}"
    }


def test_eta_calculation():

    assert haversine_km(0, 0, 0, 0) == 0

    assert haversine_km(0, 0, 0, 1) == pytest.approx(
        111.195,
        abs=0.01
    )

    assert delivery_eta_minutes(15, 4) == 27


@pytest.mark.parametrize(
    "diet,veg_type,jain_friendly,expected",
    [
        ("veg", "veg", False, True),
        ("veg", "egg", False, False),
        ("veg", "nonveg", False, False),
        ("jain", "veg", True, True),
        ("jain", "veg", False, False),
        ("eggetarian", "egg", False, True),
        ("eggetarian", "nonveg", False, False),
        ("nonveg", "nonveg", False, True)
    ]
)
def test_diet_compatibility(
    diet,
    veg_type,
    jain_friendly,
    expected
):

    dish = SimpleNamespace(
        veg_type=veg_type,
        jain_friendly=jain_friendly
    )

    assert diet_allows(dish, diet) == expected


def test_search_respects_all_constraints():

    headers = get_eval_headers(
        budget=300,
        allergens=["peanuts"]
    )

    response = client.get(
        "/api/restaurants",
        headers=headers,
        params={
            "diet": "veg",
            "max_total": 300,
            "max_eta_minutes": 30,
            "min_spice_level": 4,
            "limit": 20
        }
    )

    assert response.status_code == 200

    data = response.json()

    assert data["results"]

    for result in data["results"]:

        restaurant = result["restaurant"]

        assert restaurant["city"] == "Bengaluru"
        assert restaurant["is_open"] is True
        assert "description" not in restaurant

        for dish in result["matching_dishes"]:

            assert dish["veg_type"] == "veg"
            assert "peanut" not in dish["allergens"]
            assert dish["price"] <= 300
            assert dish["eta_minutes"] <= 30
            assert dish["spice_level"] >= 4


def test_request_cannot_override_user_diet():

    headers = get_eval_headers(diet="veg")

    response = client.get(
        "/api/restaurants",
        headers=headers,
        params={"diet": "nonveg"}
    )

    assert response.status_code == 200

    data = response.json()

    assert data["applied_constraints"]["diet"] == "veg"

    for result in data["results"]:

        for dish in result["matching_dishes"]:
            assert dish["veg_type"] == "veg"


def test_quantity_respects_budget():

    headers = get_eval_headers(budget=300)

    response = client.get(
        "/api/restaurants",
        headers=headers,
        params={"quantity": 2}
    )

    assert response.status_code == 200

    for result in response.json()["results"]:

        for dish in result["matching_dishes"]:
            assert dish["price"] * 2 <= 300


def test_get_menu_known_restaurant():

    headers = get_eval_headers()

    response = client.get(
        "/api/restaurants/R001/menu",
        headers=headers,
        params={"include_incompatible": True}
    )

    assert response.status_code == 200

    dishes = {
        item["dish"]["dish_id"]: item
        for item in response.json()["dishes"]
    }

    assert dishes["D0001"]["eligible"] is True
    assert dishes["D0002"]["eligible"] is False

    assert any(
        reason["code"] == "DIET_CONFLICT"
        for reason in dishes["D0002"]["reasons"]
    )


def test_cross_city_restaurant_rejected():

    headers = get_eval_headers(city="Hyderabad")

    response = client.get(
        "/api/restaurants/R001/menu",
        headers=headers
    )

    assert response.status_code == 404


def test_search_requires_authentication():

    response = client.get("/api/restaurants")

    assert response.status_code == 401