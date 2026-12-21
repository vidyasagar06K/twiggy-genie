from fastapi.testclient import TestClient

from backend.app.main import app


client = TestClient(app)


def get_headers(budget=1000, diet="veg"):

    response = client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": ["peanut"],
            "city": "Bengaluru",
            "budget": budget
        }
    )

    assert response.status_code == 200

    return {
        "Authorization":
            f"Bearer {response.json()['token']}"
    }


def add_dish(headers, quantity=1):

    return client.post(
        "/api/cart/items",
        headers=headers,
        json={
            "dish_id": "D0001",
            "quantity": quantity
        }
    )


def test_add_and_view_cart():

    headers = get_headers()

    response = add_dish(headers)

    assert response.status_code == 200
    assert response.json()["total"] == 343

    cart = client.get("/api/cart", headers=headers)

    assert cart.json()["items"][0]["quantity"] == 1


def test_set_quantity():

    headers = get_headers()

    assert add_dish(headers).status_code == 200

    response = client.post(
        "/api/cart/items",
        headers=headers,
        json={
            "dish_id": "D0001",
            "quantity": 2,
            "operation": "set_quantity"
        }
    )

    assert response.status_code == 200
    assert response.json()["total"] == 686


def test_cart_rejects_diet_violation():

    headers = get_headers()

    response = client.post(
        "/api/cart/items",
        headers=headers,
        json={
            "dish_id": "D0002",
            "quantity": 1
        }
    )

    assert response.status_code == 409

    assert (
        response.json()["detail"]["code"]
        == "DIET_CONFLICT"
    )


def test_cart_wide_budget_enforced():

    headers = get_headers(budget=500)

    assert add_dish(headers).status_code == 200

    rejected = add_dish(headers)

    assert rejected.status_code == 409

    cart = client.get("/api/cart", headers=headers)

    assert cart.json()["total"] == 343


def test_cart_isolation():

    first_headers = get_headers()
    second_headers = get_headers()

    assert add_dish(first_headers).status_code == 200

    first_cart = client.get(
        "/api/cart",
        headers=first_headers
    ).json()

    second_cart = client.get(
        "/api/cart",
        headers=second_headers
    ).json()

    assert first_cart["cart_id"] != second_cart["cart_id"]

    assert first_cart["total"] == 343
    assert second_cart["total"] == 0


def test_remove_cart_item():

    headers = get_headers()

    assert add_dish(headers).status_code == 200

    response = client.post(
        "/api/cart/items",
        headers=headers,
        json={
            "dish_id": "D0001",
            "operation": "remove"
        }
    )

    assert response.status_code == 200

    assert response.json()["items"] == []
    assert response.json()["total"] == 0


def test_stale_cart_version_rejected():

    headers = get_headers()

    first = add_dish(headers).json()

    old_version = first["version"]

    assert add_dish(headers).status_code == 200

    response = client.post(
        "/api/cart/items",
        headers=headers,
        json={
            "dish_id": "D0001",
            "quantity": 1,
            "expected_cart_version": old_version
        }
    )

    assert response.status_code == 409

    assert (
        response.json()["detail"]["code"]
        == "CART_CHANGED"
    )


def test_replacement_is_atomic():

    headers = get_headers()

    assert add_dish(headers).status_code == 200

    response = client.post(
        "/api/cart/items",
        headers=headers,
        json={
            "dish_id": "D0002",
            "quantity": 1,
            "operation": "replace",
            "replace_dish_id": "D0001"
        }
    )

    assert response.status_code == 409

    cart = client.get("/api/cart", headers=headers).json()

    assert cart["items"][0]["dish"]["dish_id"] == "D0001"
    assert cart["total"] == 343


def test_profile_change_invalidates_cart_eligibility():

    headers = get_headers()

    assert add_dish(headers).status_code == 200

    updated = client.patch(
        "/api/profile",
        headers=headers,
        json={"budget": 100}
    )

    assert updated.status_code == 200

    cart = client.get("/api/cart", headers=headers).json()

    assert cart["valid"] is False

    assert any(
        error["code"] == "BUDGET_EXCEEDED"
        for error in cart["violations"]
    )