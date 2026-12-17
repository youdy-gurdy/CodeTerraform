# ==========================================
# DRONE STATUS v1.1
# Unified drone state checks
# ==========================================

STALLED_STATUSES = (
    "scrambled",
    "stalled_no_battery",
    "stalled_no_oil",
    "stalled_no_route",
    "being_rescued",
)

WAITING_STATUSES = (
    "waiting_service",
    "waiting_oil",
    "waiting_bay",
    "holding_weather",
)


def get_status(drone):
    return drone.status()


def is_stalled(drone):
    return get_status(drone) in STALLED_STATUSES


def is_waiting(drone):
    return get_status(drone) in WAITING_STATUSES


def is_available(drone):
    return not is_stalled(drone)
