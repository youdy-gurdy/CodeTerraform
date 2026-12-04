# ==========================================
# SCOUTER CONTROLLER v1.0
#
# DESIGN:
# - Configure and launch multi-POI exploration.
# - Delegate navigation and persistent state handling.
# ==========================================

from scouting.exploration import run


nocturna = get_component("nocturna")
journal = get_component("journal")
notebook = get_component("notebook")
sonar = self.sonar

if notebook is None:
    raise Exception("Data Archive is required for persistent Scout state")


BASE_X = 0
BASE_Y = 0

CHARGER = "charging_station_1"

THROTTLE = 0.5
POLL_INTERVAL = 5

ENERGY_PER_METER = 0.15
RESERVE = 40


run(
    self,
    sonar,
    nocturna,
    journal,
    notebook,
    CHARGER,
    BASE_X,
    BASE_Y,
    THROTTLE,
    POLL_INTERVAL,
    ENERGY_PER_METER,
    RESERVE
)
