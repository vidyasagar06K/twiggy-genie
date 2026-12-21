CITY_COORDINATES = {
    "Bengaluru": (12.96801, 77.58710),
    "Mumbai": (19.05897, 72.87822),
    "Delhi": (28.62248, 77.21457),
    "Hyderabad": (17.38923, 78.48036),
    "Chennai": (13.06893, 80.27467),
    "Pune": (18.51159, 73.87447),
}


ALLERGEN_ALIASES = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",

    "dairy": "dairy",
    "milk": "dairy",

    "gluten": "gluten",

    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",

    "egg": "egg",
    "eggs": "egg",

    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",

    "shellfish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish",
}


def normalize_allergens(values: list[str]) -> list[str]:

    normalized = set()

    for value in values:

        key = value.strip().lower().replace(" ", "_")

        if key not in ALLERGEN_ALIASES:
            raise ValueError(
                "Unsupported or ambiguous allergen. "
                "Please select a supported allergen."
            )

        normalized.add(ALLERGEN_ALIASES[key])

    return sorted(normalized)