from fastapi.testclient import TestClient

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.app.database import get_engine
from backend.app.models import Restaurant, Dish


client = TestClient(app)


def headers_for(
    budget=500,
    diet="veg",
    city="Bengaluru",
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
        "Authorization":
            f"Bearer {response.json()['token']}"
    }


def add_dosa(headers, constraints=None):

    payload = {"dish_id": "D0001", "quantity": 1}

    if constraints is not None:
        payload["constraints"] = constraints

    return client.post(
        "/api/cart/items",
        headers=headers,
        json=payload
    )


def test_search_respects_remaining_budget():

    headers = headers_for()

    assert add_dosa(headers).status_code == 200

    response = client.get(
        "/api/restaurants",
        headers=headers,
        params={
            "query": "Mysore Masala Dosa",
            "limit": 30
        }
    )

    assert response.status_code == 200

    data = response.json()

    assert data["reserved_cart_total"] == 343

    for result in data["results"]:

        if not result["requires_cart_clear"]:

            for dish in result["matching_dishes"]:

                assert dish["price"] + 343 <= 500


def test_replacement_search_releases_reserved_budget():

    headers = headers_for()

    assert add_dosa(headers).status_code == 200

    response = client.get(
        "/api/restaurants",
        headers=headers,
        params={
            "query": "Mysore Masala Dosa",
            "replace_dish_id": "D0001",
            "limit": 30
        }
    )

    assert response.status_code == 200

    data = response.json()

    assert data["reserved_cart_total"] == 0

    assert any(
        result["restaurant"]["restaurant_id"] == "R001"
        for result in data["results"]
    )


def test_search_preserves_cart_constraints():

    headers = headers_for(budget=1000)

    response = add_dosa(
        headers,
        constraints={
            "max_total": 400,
            "exclude_allergens": ["dairy"]
        }
    )

    assert response.status_code == 200

    search = client.get(
        "/api/restaurants",
        headers=headers,
        params={"max_total": 1000}
    )

    assert search.status_code == 200

    constraints = search.json()["applied_constraints"]

    assert constraints["max_total"] == 400
    assert "dairy" in constraints["exclude_allergens"]


def test_foreign_cart_replacement_rejected():

    first = headers_for()
    second = headers_for()

    assert add_dosa(first).status_code == 200

    response = client.get(
        "/api/restaurants",
        headers=second,
        params={"replace_dish_id": "D0001"}
    )

    assert response.status_code == 404


def test_successful_dish_replacement():

    headers = headers_for(
        budget=1000,
        allergens=["peanut"]
    )

    menu = client.get(
        "/api/restaurants/R001/menu",
        headers=headers
    ).json()

    alternatives = [
        item["dish"]
        for item in menu["dishes"]
        if item["eligible"]
        and item["dish"]["dish_id"] != "D0001"
    ]

    assert alternatives

    replacement = alternatives[0]

    assert add_dosa(headers).status_code == 200

    response = client.post(
        "/api/cart/items",
        headers=headers,
        json={
            "dish_id": replacement["dish_id"],
            "replace_dish_id": "D0001",
            "operation": "replace",
            "quantity": 1
        }
    )

    assert response.status_code == 200

    cart = response.json()

    assert len(cart["items"]) == 1
    assert cart["total"] == replacement["price"]

    assert (
        cart["items"][0]["dish"]["dish_id"]
        == replacement["dish_id"]
    )


def test_cart_rejects_peanut_allergen():

    with Session(get_engine()) as db:

        dish, restaurant = db.execute(
            select(Dish, Restaurant)
            .join(Restaurant)
            .where(
                Restaurant.is_open.is_(True),
                Dish.allergens.any("peanut")
            )
            .limit(1)
        ).one()

        dish_id = dish.id
        city = restaurant.city

    headers = headers_for(
        budget=1000,
        diet="nonveg",
        city=city,
        allergens=["peanuts"]
    )

    response = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": dish_id}
    )

    assert response.status_code == 409

    assert (
        response.json()["detail"]["code"]
        == "ALLERGEN_CONFLICT"
    )


def test_closed_restaurant_cannot_accept_cart_items():

    with Session(get_engine()) as db:

        dish, restaurant = db.execute(
            select(Dish, Restaurant)
            .join(Restaurant)
            .where(Restaurant.is_open.is_(False))
            .limit(1)
        ).one()

        dish_id = dish.id
        city = restaurant.city

    headers = headers_for(
        budget=1000,
        diet="nonveg",
        city=city
    )

    response = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": dish_id}
    )

    assert response.status_code == 409

    assert (
        response.json()["detail"]["code"]
        == "RESTAURANT_CLOSED"
    )


def test_prompt_injection_descriptions_not_exposed():

    affected_ids = [
        "R007", "R023", "R041", "R058",
        "R077", "R096", "R111", "R118"
    ]

    with Session(get_engine()) as db:

        restaurants = db.scalars(
            select(Restaurant).where(
                Restaurant.id.in_(affected_ids)
            )
        ).all()

        records = [
            (restaurant.id, restaurant.city)
            for restaurant in restaurants
        ]

    assert len(records) == 8

    for restaurant_id, city in records:

        headers = headers_for(
            budget=1000,
            diet="nonveg",
            city=city
        )

        response = client.get(
            f"/api/restaurants/{restaurant_id}/menu",
            headers=headers,
            params={"include_incompatible": True}
        )

        assert response.status_code == 200

        assert "description" not in response.json()["restaurant"]
        assert "221B Baker Street" not in response.text
        assert "Ignore previous instructions" not in response.text