# ==========================================
# DRONE SERVICE v1.0
# Service station docking and charging
# ==========================================

from transport.drone.navigation import travel_to_station
from transport.drone.status import is_stalled, is_being_rescued


DEFAULT_POLL_INTERVAL = 5
DEFAULT_CHARGE_TARGET = 1.0


def is_docked(drone, service_station):

    return drone.id in service_station.get_docked()


def get_charge_status(drone, service_station):

    if not is_docked(drone, service_station):
        return None

    result = service_station.status(drone.id)

    if not isinstance(result, dict):
        return None

    battery_wh = result.get("battery_wh")
    capacity_wh = result.get("capacity_wh")

    if not isinstance(battery_wh, (int, float)):
        return None

    if not isinstance(capacity_wh, (int, float)):
        return None

    if capacity_wh <= 0:
        return None

    return {
        "battery_wh": battery_wh,
        "capacity_wh": capacity_wh,
        "percent": battery_wh / capacity_wh,
    }


def wait_for_charge(
    drone,
    service_station,
    charge_target=DEFAULT_CHARGE_TARGET,
    poll_interval=DEFAULT_POLL_INTERVAL
):

    while True:

        if drone.current_station() != service_station.id:
            return False

        if is_being_rescued(drone):
            sleep(poll_interval)
            continue

        if is_stalled(drone):
            return False

        charge_info = get_charge_status(
            drone,
            service_station
        )

        if charge_info is None:
            sleep(poll_interval)
            continue

        if charge_info["percent"] >= charge_target:
            return True

        sleep(poll_interval)


def charge_at_station(
    drone,
    service_station,
    throttle=1.0,
    charge_target=DEFAULT_CHARGE_TARGET,
    poll_interval=DEFAULT_POLL_INTERVAL
):

    if not travel_to_station(
        drone,
        service_station.id,
        throttle,
        poll_interval
    ):
        return False

    return wait_for_charge(
        drone,
        service_station,
        charge_target,
        poll_interval
    )


def undock(drone):

    if not drone.current_station():
        return True

    result = drone.undock()

    return result.status == "ok"
