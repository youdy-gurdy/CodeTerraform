# ==========================================
# SUPPLY DOCK MANAGER
# AUTOMATION ENTRY POINT v1.0
#
# DESIGN:
# - Configure the target outpost.
# - Start the Supply Dock Manager.
# ==========================================

from supply_dock.manager.controller import run


SETTINGS = {
    "OUTPOST_ID": "outpost_4",
    "POLL_INTERVAL": 5,
    "RESULT_TIMEOUT_CYCLES": 12,
    "COMPLETION_POLL_INTERVAL": 60,
    "DOCK_CLEAR_VERIFY_CYCLES": 5,
    "PRIORITY_WEEKLY": 0,
    "PRIORITY_CAMPAIGN": 1,
}


run(get_component, sleep, SETTINGS)
