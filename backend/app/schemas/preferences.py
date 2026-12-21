from pydantic import BaseModel, Field


class FavoriteDish(BaseModel):

    dish_id: str

    dish_name: str

    restaurant_id: str

    restaurant_name: str

    order_count: int

    last_quantity: int


class PreferenceMemoryResponse(BaseModel):

    past_orders_considered: int

    favorite_dishes: list[FavoriteDish] = Field(
        default_factory=list
    )