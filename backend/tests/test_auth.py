from fastapi.testclient import TestClient

from backend.app.main import app

from backend.app.auth.security import (
    hash_password,
    verify_password,
    decode_access_token
)


client = TestClient(app)


def test_password_hashing():

    password = "LocalTestPassword123!"

    hashed = hash_password(password)

    assert hashed != password
    assert verify_password(password, hashed)
    assert not verify_password("incorrect", hashed)


def test_eval_tokens_create_isolated_users():

    payload = {
        "diet": "veg",
        "allergens": ["peanuts"],
        "city": "Bengaluru",
        "budget": 300
    }

    first = client.post("/api/eval/token", json=payload)
    second = client.post("/api/eval/token", json=payload)

    assert first.status_code == 200
    assert second.status_code == 200

    assert set(first.json()) == {"token"}
    assert set(second.json()) == {"token"}

    token1 = first.json()["token"]
    token2 = second.json()["token"]

    assert decode_access_token(token1) != decode_access_token(token2)

    profile = client.get(
        "/api/profile",
        headers={"Authorization": f"Bearer {token1}"}
    )

    assert profile.status_code == 200
    assert profile.json()["allergens"] == ["peanut"]
    assert profile.json()["budget"] == 300


def test_profile_rejects_missing_token():

    response = client.get("/api/profile")

    assert response.status_code == 401


def test_profile_rejects_invalid_token():

    response = client.get(
        "/api/profile",
        headers={"Authorization": "Bearer invalid-token"}
    )

    assert response.status_code == 401


def test_eval_rejects_invalid_diet():

    response = client.post(
        "/api/eval/token",
        json={
            "diet": "invalid",
            "city": "Mumbai",
            "budget": 500,
            "allergens": []
        }
    )

    assert response.status_code == 422


def test_eval_rejects_unknown_allergen():

    response = client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "city": "Mumbai",
            "budget": 500,
            "allergens": ["unknown"]
        }
    )

    assert response.status_code == 422