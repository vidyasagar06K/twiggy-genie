import json
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from backend.app.database import get_engine
from backend.app.models import Restaurant, Dish


DATA_DIR = Path(__file__).resolve().parents[1] / "data"


def load_json(filename: str) -> list[dict]:

    path = DATA_DIR / filename

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def validate_dataset(restaurants, dishes):

    if len(restaurants) != 120:
        raise ValueError("Expected exactly 120 restaurants")

    if len(dishes) != 3000:
        raise ValueError("Expected exactly 3000 dishes")

    restaurant_ids = {item["id"] for item in restaurants}
    dish_ids = {item["id"] for item in dishes}

    expected_restaurant_ids = {
        f"R{i:03d}" for i in range(1, 121)
    }

    expected_dish_ids = {
        f"D{i:04d}" for i in range(1, 3001)
    }

    if restaurant_ids != expected_restaurant_ids:
        raise ValueError("Invalid restaurant IDs")

    if dish_ids != expected_dish_ids:
        raise ValueError("Invalid dish IDs")

    for dish in dishes:
        if dish["restaurant_id"] not in restaurant_ids:
            raise ValueError(
                f"Invalid restaurant reference: {dish['id']}"
            )


def upsert_records(session, model, records, batch_size=250):

    for start in range(0, len(records), batch_size):

        batch = records[start:start + batch_size]

        statement = insert(model).values(batch)

        update_fields = {
            column.name: statement.excluded[column.name]
            for column in model.__table__.columns
            if column.name != "id"
        }

        statement = statement.on_conflict_do_update(
            index_elements=["id"],
            set_=update_fields
        )

        session.execute(statement)


def seed_database():

    restaurants = load_json("restaurants.json")
    dishes = load_json("dishes.json")

    validate_dataset(restaurants, dishes)

    with Session(get_engine()) as session:

        with session.begin():

            upsert_records(session, Restaurant, restaurants)
            upsert_records(session, Dish, dishes)

            restaurant_count = session.scalar(
                select(func.count()).select_from(Restaurant)
            )

            dish_count = session.scalar(
                select(func.count()).select_from(Dish)
            )

            if restaurant_count != 120 or dish_count != 3000:
                raise RuntimeError("Dataset verification failed")

    print("Database seeded successfully!")
    print(f"Restaurants: {restaurant_count}")
    print(f"Dishes: {dish_count}")


if __name__ == "__main__":
    seed_database()