# ==========================================
# URANIUM COLLECTOR
# ==========================================

from collection.uranium import run


OUTPOST_ID = "outpost_18"

WEATHER_STATE_KEY = "weather.uranium.events"
COLLECTOR_STATE_KEY = "uranium.collector.events"


run(
    self,
    OUTPOST_ID,
    WEATHER_STATE_KEY,
    COLLECTOR_STATE_KEY
)
