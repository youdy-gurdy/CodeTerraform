# ==========================================
# CONSTRUCTION POWER v1.1
# Battery-aware route execution and recovery
# ==========================================

from vehicle.power import swap_batteries

from .navigation import (
    travel_to_location,
    return_to_base,
)


DRIVE_WH_PER_METER = 0.1364
BATTERY_MARGIN = 20
ARRIVAL_DISTANCE = 2


def get_distance(x1, y1, x2, y2):

    dx = x2 - x1
    dy = y2 - y1

    return (dx * dx + dy * dy) ** 0.5


def get_return_distance(x, y, base_x, base_y):

    return get_distance(
        x,
        y,
        base_x,
        base_y
    )


def estimate_remaining_distance(
    target_x,
    target_y,
    remaining_stops,
    base_x,
    base_y
):

    total = 0

    previous_x = target_x
    previous_y = target_y

    for stop in remaining_stops:

        stop_x = stop[0]
        stop_y = stop[1]

        total += get_distance(
            previous_x,
            previous_y,
            stop_x,
            stop_y
        )

        previous_x = stop_x
        previous_y = stop_y

    total += get_distance(
        previous_x,
        previous_y,
        base_x,
        base_y
    )

    return total


def recover_battery(
    pioneer,
    outpost_id,
    base_x,
    base_y
):

    print("=== BATTERY RECOVERY ===")

    return_distance = pioneer.nav.get_distance_to(
        base_x,
        base_y
    )

    current_wh = pioneer.battery.wh()

    return_energy = (
        return_distance * DRIVE_WH_PER_METER
        + BATTERY_MARGIN
    )

    if current_wh < return_energy:

        print("Battery recovery failed: insufficient return energy")
        print("Required:", round(return_energy, 2))
        print("Available:", round(current_wh, 2))

        return False

    if not return_to_base(
        pioneer,
        base_x,
        base_y
    ):

        print("Battery recovery failed: base not reached")
        return False

    result = swap_batteries(
        pioneer,
        outpost_id
    )

    if not result:

        print("Battery recovery failed")
        return False

    if pioneer.battery.level() < 1.0:

        print("Battery recovery incomplete")
        return False

    print("Battery recovery completed")

    return True


def travel_with_reserve(
    pioneer,
    target_x,
    target_y,
    base_x,
    base_y,
    outpost_id,
    remaining_stops=None
):

    remaining_stops = remaining_stops or []

    while True:

        outbound_distance = pioneer.nav.get_distance_to(
            target_x,
            target_y
        )

        remaining_distance = estimate_remaining_distance(
            target_x,
            target_y,
            remaining_stops,
            base_x,
            base_y
        )

        required_energy = (
            outbound_distance + remaining_distance
        ) * DRIVE_WH_PER_METER + BATTERY_MARGIN

        current_wh = pioneer.battery.wh()

        print(
            "Planned route distance:",
            round(outbound_distance + remaining_distance, 1)
        )

        print(
            "Required route energy:",
            round(required_energy, 2),
            "Wh"
        )

        print(
            "Current battery:",
            round(current_wh, 2),
            "Wh"
        )

        if current_wh >= required_energy:
            break

        print("Remaining route exceeds current battery")

        if not recover_battery(
            pioneer,
            outpost_id,
            base_x,
            base_y
        ):
            return False

        current_wh = pioneer.battery.wh()

        outbound_distance = pioneer.nav.get_distance_to(
            target_x,
            target_y
        )

        remaining_distance = estimate_remaining_distance(
            target_x,
            target_y,
            remaining_stops,
            base_x,
            base_y
        )

        required_energy = (
            outbound_distance + remaining_distance
        ) * DRIVE_WH_PER_METER + BATTERY_MARGIN

        if current_wh >= required_energy:
            break

        # The complete remaining route does not fit in one battery.
        # Travel only when the next stop and return to base are feasible.
        next_return_distance = get_return_distance(
            target_x,
            target_y,
            base_x,
            base_y
        )

        next_leg_energy = (
            outbound_distance + next_return_distance
        ) * DRIVE_WH_PER_METER + BATTERY_MARGIN

        print(
            "Next stop and return energy:",
            round(next_leg_energy, 2),
            "Wh"
        )

        if current_wh < next_leg_energy:

            print("Battery insufficient for next stop and return")
            return False

        # The next stop is safe, but the remaining itinerary
        # will be reconsidered before the following stop.
        break

    if not travel_to_location(
        pioneer,
        target_x,
        target_y
    ):
        return False

    actual_return_distance = pioneer.nav.get_distance_to(
        base_x,
        base_y
    )

    current_wh = pioneer.battery.wh()

    return_energy = (
        actual_return_distance * DRIVE_WH_PER_METER
        + BATTERY_MARGIN
    )

    print(
        "Arrival battery:",
        round(current_wh, 2),
        "Wh"
    )

    print(
        "Actual return reserve:",
        round(return_energy, 2),
        "Wh"
    )

    if current_wh < return_energy:

        print("Return reserve verification failed")
        return False

    return True
