import math


EARTH_RADIUS_KM = 6371.0
DELIVERY_SPEED_KMPH = 20.0


def haversine_km(
    lat1: float,
    lng1: float,
    lat2: float,
    lng2: float
) -> float:

    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)

    delta_lat = math.radians(lat2 - lat1)
    delta_lng = math.radians(lng2 - lng1)

    a = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1_rad)
        * math.cos(lat2_rad)
        * math.sin(delta_lng / 2) ** 2
    )

    a = min(1.0, max(0.0, a))

    c = 2 * math.asin(math.sqrt(a))

    return EARTH_RADIUS_KM * c


def travel_time_minutes(distance_km: float) -> int:

    return math.ceil(
        (distance_km / DELIVERY_SPEED_KMPH) * 60
    )


def delivery_eta_minutes(
    prep_minutes: int,
    distance_km: float
) -> int:

    return prep_minutes + travel_time_minutes(distance_km)