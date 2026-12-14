# ==========================================
# DRONE STATUS v1.0
# Drone state and availability checks
# ==========================================

STALLED_STATUSES = (
    "scrambled",
    "stalled_no_battery",
    "stalled_no_oil",
    "stalled_no_route",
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


def is_being_rescued(drone):

    return drone.is_being_rescued()


def is_waiting(drone):

    return get_status(drone) in WAITING_STATUSES


def is_available(drone):

    if is_stalled(drone):
        return False

    if is_being_rescued(drone):
        return False

    return True