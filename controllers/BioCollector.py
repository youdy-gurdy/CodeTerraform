# ==========================================
# BIO COLLECTOR
# ==========================================

from collection.bio import run


OUTPOST_ID = "outpost_16"

SITES = (
    (750, 420),
    (680, -180),
    (-520, 670),
)


run(self, OUTPOST_ID, SITES)