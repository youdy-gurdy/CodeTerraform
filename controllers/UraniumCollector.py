# ==========================================
# URANIUM COLLECTOR
#
# RUN URANIUM COLLECTION
# ==========================================

from collection.uranium import run


OUTPOST_ID = "outpost_18"

WEATHER_STATE_KEY = "weather.uranium.events"


run(
    self,
    OUTPOST_ID,
    WEATHER_STATE_KEY
)
