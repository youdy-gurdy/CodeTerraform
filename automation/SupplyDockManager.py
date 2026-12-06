# ==========================================
# SUPPLY DOCK MANAGER v1.1
#
# DESIGN:
# - Manage multiple Supply Docks from one manager.
# - Configure managed outposts in OUTPOST_IDS.
# ==========================================

from supply_dock.manager.controller import run


# Add or remove outpost IDs to configure managed Supply Docks.
OUTPOST_IDS = [
    "outpost_4",
    "outpost_6",
    "outpost_7",
]


POLL_INTERVAL = 5
RESULT_TIMEOUT_CYCLES = 12
COMPLETION_POLL_INTERVAL = 30

PRIORITY_WEEKLY = 0
PRIORITY_CAMPAIGN = 1


SETTINGS = {
    "OUTPOST_IDS": OUTPOST_IDS,
    "POLL_INTERVAL": POLL_INTERVAL,
    "RESULT_TIMEOUT_CYCLES": RESULT_TIMEOUT_CYCLES,
    "COMPLETION_POLL_INTERVAL": COMPLETION_POLL_INTERVAL,
    "PRIORITY_WEEKLY": PRIORITY_WEEKLY,
    "PRIORITY_CAMPAIGN": PRIORITY_CAMPAIGN,
}


run(get_component, sleep, SETTINGS)
