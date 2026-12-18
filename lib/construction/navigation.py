# ==========================================
# CONSTRUCTION NAVIGATION v1.1
# Pioneer movement and stopping
# ==========================================

from transport.pioneer.navigation import (
    travel_to,
    return_to_base as vehicle_return_to_base,
)


ARRIVAL_DISTANCE = 2
RESERVE_CHECK_INTERVAL = 1
TRAVEL_THROTTLE = 1.0


def travel_to_location(
    pioneer,
    target_x,
    target_y,
    abort_check=None
):

    travel_to(
        pioneer,
        target_x,
        target_y,
        throttle=TRAVEL_THROTTLE,
        poll_interval=RESERVE_CHECK_INTERVAL,
        abort_check=abort_check
    )

    distance = pioneer.nav.get_distance_to(
        target_x,
        target_y
    )

    if distance > ARRIVAL_DISTANCE:

        print(
            "Navigation failed:",
            round(distance, 2)
        )

        return False

    pioneer.nav.brake()

    return True


def return_to_base(pioneer, base_x, base_y):

    vehicle_return_to_base(
        pioneer,
        base_x,
        base_y,
        throttle=TRAVEL_THROTTLE
    )

    distance = pioneer.nav.get_distance_to(
        base_x,
        base_y
    )

    pioneer.nav.brake()

    if distance > ARRIVAL_DISTANCE:

        print(
            "Base arrival failed:",
            round(distance, 2)
        )

        return False

    return True


def stop(pioneer):

    pioneer.nav.brake()