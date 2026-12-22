# ==========================================
# CONSTRUCTION POWER v1.5
# Battery-aware route planning and recovery
# ==========================================

from transport.pioneer.power import swap_batteries
from transport.pioneer.navigation import get_drive_energy_multiplier

from .navigation import (
    travel_to_location,
    return_to_base,
)


DRIVE_WH_PER_METER = 0.1364
BATTERY_MARGIN = 20
MAX_TRAVEL_ATTEMPTS = 2


def get_required_energy(distance, pioneer):

    multiplier = get_drive_energy_multiplier(pioneer)

    return (
        distance
        * DRIVE_WH_PER_METER
        * multiplier
        + BATTERY_MARGIN
    )


def get_return_energy(pioneer, base_x, base_y):

    return_distance = pioneer.nav.get_distance_to(
        base_x,
        base_y
    )

    return get_required_energy(
        return_distance,
        pioneer
    )


def get_distance(x1, y1, x2, y2):

    dx = x2 - x1
    dy = y2 - y1

    return (dx * dx + dy * dy) ** 0.5


def normalize_stops(remaining_stops):

    if remaining_stops is None:
        return []

    stops = []

    for stop in remaining_stops:

        if isinstance(stop, dict):

            x = stop.get("x")
            y = stop.get("y")

        elif isinstance(stop, (list, tuple)) and len(stop) >= 2:

            x = stop[0]
            y = stop[1]

        else:

            return None

        if (
            isinstance(x, bool)
            or isinstance(y, bool)
            or not isinstance(x, (int, float))
            or not isinstance(y, (int, float))
        ):

            return None

        stops.append((x, y))

    return stops


def estimate_remaining_route(
    pioneer,
    target_x,
    target_y,
    remaining_stops,
    base_x,
    base_y
):

    stops = normalize_stops(
        remaining_stops
    )

    if stops is None:
        return None

    total_distance = pioneer.nav.get_distance_to(
        target_x,
        target_y
    )

    previous_x = target_x
    previous_y = target_y

    for stop_x, stop_y in stops:

        total_distance += get_distance(
            previous_x,
            previous_y,
            stop_x,
            stop_y
        )

        previous_x = stop_x
        previous_y = stop_y

    total_distance += get_distance(
        previous_x,
        previous_y,
        base_x,
        base_y
    )

    return total_distance


def can_complete_next_leg(
    pioneer,
    target_x,
    target_y,
    base_x,
    base_y
):

    outbound_distance = pioneer.nav.get_distance_to(
        target_x,
        target_y
    )

    current_return_distance = pioneer.nav.get_distance_to(
        base_x,
        base_y
    )

    required_distance = (
        outbound_distance * 2
        + current_return_distance
    )

    required_energy = get_required_energy(
        required_distance,
        pioneer
    )

    current_wh = pioneer.battery.wh()

    print(
        "Next stop round-trip distance:",
        round(required_distance, 1)
    )

    print(
        "Next stop round-trip energy:",
        round(required_energy, 2),
        "Wh"
    )

    print(
        "Current battery:",
        round(current_wh, 2),
        "Wh"
    )

    return current_wh >= required_energy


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

    return_energy = get_required_energy(
        return_distance,
        pioneer
    )

    print(
        "Emergency return distance:",
        round(return_distance, 2)
    )

    print(
        "Estimated return energy:",
        round(return_energy, 2),
        "Wh"
    )

    print(
        "Available battery:",
        round(current_wh, 2),
        "Wh"
    )

    if current_wh < return_energy:

        print(
            "WARNING: Estimated return energy exceeds battery."
        )

        print(
            "Attempting emergency return anyway."
        )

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

    multiplier = get_drive_energy_multiplier(pioneer)

    print(
        "Drive energy multiplier:",
        multiplier
    )

    route_distance = estimate_remaining_route(
        pioneer,
        target_x,
        target_y,
        remaining_stops,
        base_x,
        base_y
    )

    if route_distance is None:

        print("Travel aborted: invalid remaining route")
        return False

    route_energy = get_required_energy(
        route_distance,
        pioneer
    )

    print(
        "Remaining route distance:",
        round(route_distance, 1)
    )

    print(
        "Remaining route energy:",
        round(route_energy, 2),
        "Wh"
    )

    current_wh = pioneer.battery.wh()

    if current_wh >= route_energy:

        print("Remaining route fits current battery")

    else:

        print("Remaining route exceeds current battery")

        if not can_complete_next_leg(
            pioneer,
            target_x,
            target_y,
            base_x,
            base_y
        ):

            print("Next stop cannot be completed safely")

            if not recover_battery(
                pioneer,
                outpost_id,
                base_x,
                base_y
            ):
                return False

            if not can_complete_next_leg(
                pioneer,
                target_x,
                target_y,
                base_x,
                base_y
            ):

                print("Next stop cannot be completed with a full battery")
                return False

        else:

            print(
                "Continuing to next stop; "
                "remaining route will be reassessed afterward"
            )

    for attempt in range(MAX_TRAVEL_ATTEMPTS):

        reserve_state = {
            "triggered": False,
        }

        def check_return_reserve():

            return_energy = get_return_energy(
                pioneer,
                base_x,
                base_y
            )

            current_wh = pioneer.battery.wh()

            if current_wh <= return_energy:

                reserve_state["triggered"] = True

                print(
                    "Travel interrupted: return reserve reached",
                    "Required:",
                    round(return_energy, 2),
                    "Available:",
                    round(current_wh, 2)
                )

                return True

            return False

        if travel_to_location(
            pioneer,
            target_x,
            target_y,
            abort_check=check_return_reserve
        ):

            return_energy = get_return_energy(
                pioneer,
                base_x,
                base_y
            )

            current_wh = pioneer.battery.wh()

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

            if current_wh >= return_energy:
                return True

            print("Return reserve verification failed")

            if not recover_battery(
                pioneer,
                outpost_id,
                base_x,
                base_y
            ):
                return False

            if attempt + 1 >= MAX_TRAVEL_ATTEMPTS:
                return False

            continue

        if not reserve_state["triggered"]:

            print("Navigation failed before reaching target")
            return False

        print("Returning to base for battery recovery")

        if not recover_battery(
            pioneer,
            outpost_id,
            base_x,
            base_y
        ):
            return False

        if attempt + 1 >= MAX_TRAVEL_ATTEMPTS:

            print("Travel stopped after battery recovery")
            return False

    return False
