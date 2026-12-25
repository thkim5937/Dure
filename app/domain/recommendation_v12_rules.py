"""Recommendation rules v1.2 data (PRD 14.A, D-68): constants, catalogs, category compatibility.

Data only. No scoring logic here. Pure domain: no web or database imports.
"""

from app.domain.catalog import MOOD_TAGS, SLOW_TIMES, TARGET_CUSTOMERS
from app.domain.collab_request import CollabType

# Weights (PRD 14.A.1)
W_CAT = W_CUST = W_MOOD = W_HOT = W_LOC = 0.18
W_COLLAB = 0.10
COLLAB_NEUTRAL = 0.5
OPEN_POST_BONUS = 0.1
SCORE_CAP = 1.0
NO_PHOTO_FACTOR = 0.8
COMPAT_NEUTRAL = 0.5
LIST_SIZE = 3
DISPLAY_FLOOR = 0.0  # unused recovery constant
REQUIRE_VERIFIED = True
MODEL_VERSION = "rules-v1"
PRIOR_STRENGTH_K = 5
N_MIN = 3

# Reason thresholds
REASON_CAT_MIN = 0.6
REASON_CUST_MIN = 0.5
REASON_MOOD_MIN = 0.5
REASON_HOT_MIN = 0.5
REASON_LOC_EXACT = 1.0

# Catalogs. Customers, time slots and mood tags are the existing app.domain.catalog values.
CATEGORIES = (
    "bakery", "bar", "bookstore", "cafe", "fitness", "flower",
    "gallery", "pottery", "restaurant", "vintage", "activity", "other",
)  # fmt: skip
TARGET_CUSTOMER_VALUES = TARGET_CUSTOMERS
TIME_SLOTS = SLOW_TIMES
MOOD_TAG_VALUES = MOOD_TAGS
COLLAB_TYPES = tuple(CollabType)
F_AND_B = frozenset({"bakery", "bar", "cafe", "restaurant"})

# Symmetric table, stored once per unordered pair (55 entries). "other" has no entries: it scores COMPAT_NEUTRAL.
_ROWS: dict[str, dict[str, float]] = {
    "bakery": {"bar": 0.4, "bookstore": 0.6, "cafe": 0.7, "fitness": 0.3, "flower": 0.8,
               "gallery": 0.6, "pottery": 0.6, "restaurant": 0.5, "vintage": 0.5, "activity": 0.5},
    "bar": {"bookstore": 0.6, "cafe": 0.4, "fitness": 0.1, "flower": 0.4, "gallery": 0.7,
            "pottery": 0.5, "restaurant": 0.4, "vintage": 0.5, "activity": 0.5},
    "bookstore": {"cafe": 0.8, "fitness": 0.3, "flower": 0.6, "gallery": 0.8, "pottery": 0.6,
                  "restaurant": 0.5, "vintage": 0.7, "activity": 0.4},
    "cafe": {"fitness": 0.3, "flower": 0.7, "gallery": 0.8, "pottery": 0.7, "restaurant": 0.4,
             "vintage": 0.7, "activity": 0.7},
    "fitness": {"flower": 0.2, "gallery": 0.2, "pottery": 0.3, "restaurant": 0.3, "vintage": 0.2,
                "activity": 0.3},
    "flower": {"gallery": 0.6, "pottery": 0.8, "restaurant": 0.6, "vintage": 0.6, "activity": 0.4},
    "gallery": {"pottery": 0.8, "restaurant": 0.5, "vintage": 0.7, "activity": 0.6},
    "pottery": {"restaurant": 0.6, "vintage": 0.7, "activity": 0.5},
    "restaurant": {"vintage": 0.4, "activity": 0.6},
    "vintage": {"activity": 0.5},
}  # fmt: skip
CATEGORY_COMPAT: dict[frozenset[str], float] = {
    frozenset((a, b)): v for a, row in _ROWS.items() for b, v in row.items()
}
