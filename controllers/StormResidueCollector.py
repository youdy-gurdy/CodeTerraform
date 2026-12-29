# ==========================================
# STORM RESIDUE COLLECTOR
#
# RUN STORM RESIDUE COLLECTION
# ==========================================

from collection.storm_residue import run


OUTPOST_ID = "outpost_18"

WEATHER_STATE_KEY = "weather.storm.events"


run(
    self,
    OUTPOST_ID,
    WEATHER_STATE_KEY
)
