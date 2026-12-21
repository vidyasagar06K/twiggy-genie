import uuid

from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.services import orders as order_service


client = TestClient(app)


def create_user():

    response = client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "allergens": [],
            "city": "Bengaluru",
            "budget": 1000,
        },
    )

    assert response.status_code == 200

    return {
        "Authorization": (
            f"Bearer {response.json()['token']}"
        )
    }


def create_order(headers):

    response = client.post(
        "/api/cart/items",
        headers=headers,
        json={
            "dish_id": "D0001",
            "quantity": 1,
            "operation": "add",
        },
    )

    assert response.status_code == 200

    preview = client.post(
        "/api/cart/preview",
        headers=headers,
        json={},
    )

    assert preview.status_code == 200

    response = client.post(
        "/api/orders",
        headers=headers,
        json={
            "confirmation_id": (
                preview.json()["confirmation_id"]
            ),
        },
    )

    assert response.status_code == 200

    return response.json()["order"]


def set_elapsed_time(
    monkeypatch,
    order,
    seconds,
):

    placed_at = datetime.fromisoformat(
        order["placed_at"].replace("Z", "+00:00")
    )

    monkeypatch.setattr(
        order_service,
        "utc_now",
        lambda: placed_at + timedelta(
            seconds=seconds
        ),
    )


def test_track_new_order(monkeypatch):

    headers = create_user()

    order = create_order(headers)

    set_elapsed_time(
        monkeypatch,
        order,
        1,
    )

    response = client.get(
        f"/api/orders/{order['order_id']}",
        headers=headers,
    )

    assert response.status_code == 200

    result = response.json()

    assert result["status"] == "PLACED"
    assert result["can_cancel"] is True
    assert result["next_status"] == "ACCEPTED"


def test_order_progresses_and_preserves_events(monkeypatch):

    headers = create_user()

    order = create_order(headers)

    duration = max(
        order_service.MIN_SIMULATION_SECONDS,
        order["eta_minutes"]
        * order_service.SIMULATION_SECONDS_PER_ETA_MINUTE,
    )

    set_elapsed_time(
        monkeypatch,
        order,
        duration // 10 + 1,
    )

    accepted = client.get(
        f"/api/orders/{order['order_id']}",
        headers=headers,
    )

    assert accepted.status_code == 200
    assert accepted.json()["status"] == "ACCEPTED"

    set_elapsed_time(
        monkeypatch,
        order,
        duration + 1,
    )

    delivered = client.get(
        f"/api/orders/{order['order_id']}",
        headers=headers,
    )

    assert delivered.status_code == 200

    result = delivered.json()

    assert result["status"] == "DELIVERED"

    assert [
        event["status"]
        for event in result["events"]
    ] == [
        "PLACED",
        "ACCEPTED",
        "PREPARING",
        "OUT_FOR_DELIVERY",
        "DELIVERED",
    ]

    assert result["can_cancel"] is False
    assert result["remaining_simulation_seconds"] == 0

    repeated = client.get(
        f"/api/orders/{order['order_id']}",
        headers=headers,
    )

    assert len(repeated.json()["events"]) == 5


def test_cancel_before_preparation(monkeypatch):

    headers = create_user()

    order = create_order(headers)

    set_elapsed_time(
        monkeypatch,
        order,
        1,
    )

    response = client.post(
        f"/api/orders/{order['order_id']}/cancel",
        headers=headers,
        json={
            "reason": "Changed my mind",
        },
    )

    assert response.status_code == 200

    result = response.json()

    assert result["status"] == "CANCELLED"
    assert result["can_cancel"] is False
    assert result["cancellation_reason"] == "Changed my mind"
    assert result["events"][-1]["status"] == "CANCELLED"


def test_cancelled_order_does_not_progress(monkeypatch):

    headers = create_user()

    order = create_order(headers)

    set_elapsed_time(
        monkeypatch,
        order,
        1,
    )

    cancelled = client.post(
        f"/api/orders/{order['order_id']}/cancel",
        headers=headers,
        json={},
    )

    assert cancelled.status_code == 200

    set_elapsed_time(
        monkeypatch,
        order,
        10000,
    )

    tracked = client.get(
        f"/api/orders/{order['order_id']}",
        headers=headers,
    )

    assert tracked.json()["status"] == "CANCELLED"

    repeated = client.post(
        f"/api/orders/{order['order_id']}/cancel",
        headers=headers,
        json={},
    )

    assert repeated.status_code == 200

    assert [
        event["status"]
        for event in repeated.json()["events"]
    ] == [
        "PLACED",
        "CANCELLED",
    ]


def test_cannot_cancel_after_preparation(monkeypatch):

    headers = create_user()

    order = create_order(headers)

    duration = max(
        order_service.MIN_SIMULATION_SECONDS,
        order["eta_minutes"]
        * order_service.SIMULATION_SECONDS_PER_ETA_MINUTE,
    )

    set_elapsed_time(
        monkeypatch,
        order,
        duration * 3 // 10 + 1,
    )

    response = client.post(
        f"/api/orders/{order['order_id']}/cancel",
        headers=headers,
        json={},
    )

    assert response.status_code == 409

    assert (
        response.json()["detail"]["code"]
        == "ORDER_NOT_CANCELLABLE"
    )

    tracked = client.get(
        f"/api/orders/{order['order_id']}",
        headers=headers,
    )

    assert tracked.json()["status"] == "PREPARING"


def test_order_access_is_user_scoped():

    owner = create_user()
    other_user = create_user()

    order = create_order(owner)

    tracking = client.get(
        f"/api/orders/{order['order_id']}",
        headers=other_user,
    )

    assert tracking.status_code == 404

    cancellation = client.post(
        f"/api/orders/{order['order_id']}/cancel",
        headers=other_user,
        json={},
    )

    assert cancellation.status_code == 404


def test_order_history_isolated_and_paginated():

    owner = create_user()
    other_user = create_user()

    first_order = create_order(owner)
    second_order = create_order(owner)

    create_order(other_user)

    response = client.get(
        "/api/orders?limit=1&offset=0",
        headers=owner,
    )

    assert response.status_code == 200

    result = response.json()

    assert result["total_count"] == 2

    assert len(result["orders"]) == 1

    assert (
        result["orders"][0]["order_id"]
        == second_order["order_id"]
    )

    next_page = client.get(
        "/api/orders?limit=1&offset=1",
        headers=owner,
    )

    assert next_page.status_code == 200

    assert (
        next_page.json()["orders"][0]["order_id"]
        == first_order["order_id"]
    )


def test_unknown_order_returns_404():

    headers = create_user()

    unknown_order_id = uuid.uuid4()

    response = client.get(
        f"/api/orders/{unknown_order_id}",
        headers=headers,
    )

    assert response.status_code == 404