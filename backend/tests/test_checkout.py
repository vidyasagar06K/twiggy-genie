from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.app.database import get_engine
from backend.app.models import OrderConfirmation

from backend.app.services.checkout import (
    hash_confirmation_id,
)


client = TestClient(app)


def create_eval_user(budget=1000):

    response = client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "allergens": [],
            "city": "Bengaluru",
            "budget": budget,
        },
    )

    assert response.status_code == 200

    token = response.json()["token"]

    return {
        "Authorization": f"Bearer {token}"
    }


def add_item(headers, quantity=1):

    response = client.post(
        "/api/cart/items",
        headers=headers,
        json={
            "dish_id": "D0001",
            "quantity": quantity,
            "operation": "add",
        },
    )

    assert response.status_code == 200, response.text

    return response.json()


def create_preview(headers):

    response = client.post(
        "/api/cart/preview",
        headers=headers,
        json={},
    )

    assert response.status_code == 200, response.text

    return response.json()


def confirm_order(headers, confirmation_id):

    return client.post(
        "/api/orders",
        headers=headers,
        json={
            "confirmation_id": confirmation_id,
        },
    )


def test_empty_cart_cannot_preview():

    headers = create_eval_user()

    response = client.post(
        "/api/cart/preview",
        headers=headers,
        json={},
    )

    assert response.status_code == 409


def test_normal_order_placement():

    headers = create_eval_user()

    add_item(headers)

    preview = create_preview(headers)

    assert preview["total"] == 343
    assert preview["requires_additional_confirmation"] is False

    cart_before = client.get(
        "/api/cart",
        headers=headers,
    ).json()

    assert len(cart_before["items"]) == 1

    response = confirm_order(
        headers,
        preview["confirmation_id"],
    )

    assert response.status_code == 200, response.text

    result = response.json()

    assert result["outcome"] == "placed"
    assert result["order"]["status"] == "PLACED"
    assert result["order"]["total"] == 343
    assert result["order"]["events"][0]["status"] == "PLACED"

    cart_after = client.get(
        "/api/cart",
        headers=headers,
    ).json()

    assert cart_after["items"] == []
    assert cart_after["total"] == 0


def test_confirmation_replay_rejected():

    headers = create_eval_user()

    add_item(headers)

    preview = create_preview(headers)

    confirmation_id = preview["confirmation_id"]

    first = confirm_order(
        headers,
        confirmation_id,
    )

    assert first.status_code == 200

    second = confirm_order(
        headers,
        confirmation_id,
    )

    assert second.status_code == 409


def test_confirmation_is_user_scoped():

    owner = create_eval_user()
    other_user = create_eval_user()

    add_item(owner)

    preview = create_preview(owner)

    response = confirm_order(
        other_user,
        preview["confirmation_id"],
    )

    assert response.status_code == 409

    owner_response = confirm_order(
        owner,
        preview["confirmation_id"],
    )

    assert owner_response.status_code == 200


def test_cart_change_invalidates_confirmation():

    headers = create_eval_user()

    add_item(headers)

    preview = create_preview(headers)

    add_item(headers)

    response = confirm_order(
        headers,
        preview["confirmation_id"],
    )

    assert response.status_code == 409


def test_profile_change_invalidates_confirmation():

    headers = create_eval_user()

    add_item(headers)

    preview = create_preview(headers)

    profile_response = client.patch(
        "/api/profile",
        headers=headers,
        json={
            "budget": 900,
        },
    )

    assert profile_response.status_code == 200

    response = confirm_order(
        headers,
        preview["confirmation_id"],
    )

    assert response.status_code == 409


def test_new_preview_revokes_previous_confirmation():

    headers = create_eval_user()

    add_item(headers)

    first_preview = create_preview(headers)
    second_preview = create_preview(headers)

    assert (
        first_preview["confirmation_id"]
        != second_preview["confirmation_id"]
    )

    old_response = confirm_order(
        headers,
        first_preview["confirmation_id"],
    )

    assert old_response.status_code == 409

    new_response = confirm_order(
        headers,
        second_preview["confirmation_id"],
    )

    assert new_response.status_code == 200


def test_expired_confirmation_rejected():

    headers = create_eval_user()

    add_item(headers)

    preview = create_preview(headers)

    confirmation_id = preview["confirmation_id"]

    with Session(get_engine()) as db:

        confirmation = db.get(
            OrderConfirmation,
            hash_confirmation_id(confirmation_id),
        )

        assert confirmation is not None

        confirmation.expires_at = (
            datetime.now(timezone.utc)
            - timedelta(seconds=1)
        )

        db.commit()

    response = confirm_order(
        headers,
        confirmation_id,
    )

    assert response.status_code == 409


def test_high_value_requires_second_confirmation():

    headers = create_eval_user(
        budget=3000
    )

    add_item(
        headers,
        quantity=6,
    )

    preview = create_preview(headers)

    assert preview["total"] == 2058
    assert preview["requires_additional_confirmation"] is True

    first_response = confirm_order(
        headers,
        preview["confirmation_id"],
    )

    assert first_response.status_code == 200

    first_result = first_response.json()

    assert (
        first_result["outcome"]
        == "additional_confirmation_required"
    )

    assert first_result["order"] is None

    assert (
        first_result["confirmation_id"]
        != preview["confirmation_id"]
    )

    cart = client.get(
        "/api/cart",
        headers=headers,
    ).json()

    assert cart["total"] == 2058

    second_response = confirm_order(
        headers,
        first_result["confirmation_id"],
    )

    assert second_response.status_code == 200

    second_result = second_response.json()

    assert second_result["outcome"] == "placed"
    assert second_result["order"]["total"] == 2058

    cart_after = client.get(
        "/api/cart",
        headers=headers,
    ).json()

    assert cart_after["items"] == []


def test_missing_or_unknown_confirmation_rejected():

    headers = create_eval_user()

    add_item(headers)

    missing = client.post(
        "/api/orders",
        headers=headers,
        json={},
    )

    assert missing.status_code == 422

    unknown = confirm_order(
        headers,
        "invalid-confirmation-id",
    )

    assert unknown.status_code == 409