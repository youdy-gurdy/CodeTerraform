# ==========================================
# DRONE NAVIGATION v1.2
# Unified drone movement
# ==========================================

from transport.drone.status import is_stalled


DEFAULT_POLL_INTERVAL = 5
DEFAULT_ARRIVAL_DISTANCE = 2


def wait_for_undock(
    drone,
    poll_interval=DEFAULT_POLL_INTERVAL
):

    while drone.current_station() != "":

        if is_stalled(drone):
            return False

        sleep(poll_interval)

    return True


def undock(
    drone,
    poll_interval=DEFAULT_POLL_INTERVAL
):

    if drone.current_station() == "":
        return True

    result = drone.undock()

    if result.status != "ok":
        return False

    return wait_for_undock(
        drone,
        poll_interval
    )


def wait_for_station(
    drone,
    station_id,
    poll_interval=DEFAULT_POLL_INTERVAL
):

    while drone.current_station() != station_id:

        if is_stalled(drone):
            return False

        sleep(poll_interval)

    return True


def wait_for_drill(
    drone,
    drill_id,
    poll_interval=DEFAULT_POLL_INTERVAL
):

    while drone.current_drill() != drill_id:

        if is_stalled(drone):
            return False

        sleep(poll_interval)

    return True


def wait_for_coordinates(
    drone,
    target_x,
    target_y,
    arrival_distance=DEFAULT_ARRIVAL_DISTANCE,
    poll_interval=DEFAULT_POLL_INTERVAL
):

    while drone.get_distance_to(
        target_x,
        target_y
    ) > arrival_distance:

        if is_stalled(drone):
            return False

        sleep(poll_interval)

    return True


def set_throttle(drone, throttle):

    result = drone.set_throttle(throttle)

    return result.status == "ok"


def travel_to_station(
    drone,
    station_id,
    throttle=1.0,
    poll_interval=DEFAULT_POLL_INTERVAL
):

    if drone.current_station() == station_id:
        return True

    while True:

        action = drone.go_to_station(station_id)

        if action.status in ("ok", "traveling"):
            break

        if action.status == "busy":
            sleep(poll_interval)
            continue

        return False

    if not set_throttle(drone, throttle):
        return False

    return wait_for_station(
        drone,
        station_id,
        poll_interval
    )


def travel_to_drill(
    drone,
    drill_id,
    throttle=1.0,
    poll_interval=DEFAULT_POLL_INTERVAL
):

    if drone.current_drill() == drill_id:
        return True

    if not undock(drone, poll_interval):
        return False

    action = drone.go_to_drill(drill_id)

    if action.status != "ok":
        return False

    if not set_throttle(drone, throttle):
        return False

    return wait_for_drill(
        drone,
        drill_id,
        poll_interval
    )


def travel_to_coordinates(
    drone,
    target_x,
    target_y,
    throttle=1.0,
    arrival_distance=DEFAULT_ARRIVAL_DISTANCE,
    poll_interval=DEFAULT_POLL_INTERVAL
):

    if drone.get_distance_to(
        target_x,
        target_y
    ) <= arrival_distance:
        return True

    if not undock(drone, poll_interval):
        return False

    action = drone.go_to(
        target_x,
        target_y
    )

    if action.status != "ok":
        return False

    if not set_throttle(drone, throttle):
        return False

    return wait_for_coordinates(
        drone,
        target_x,
        target_y,
        arrival_distance,
        poll_interval
    )
