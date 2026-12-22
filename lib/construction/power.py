# ==========================================
# CONSTRUCTION POWER v1.6
# Battery recovery and route energy estimation
# ==========================================

from transport.pioneer.power import swap_batteries
from transport.pioneer.navigation import (
    get_drive_energy_per_meter,
)

from .navigation import (
    TRAVEL_THROTTLE,
    travel_to_location,
    return_to_base,
)


BATTERY_MARGIN = 20
MAX_RETURN_RECOVERIES = 2


def get_required_energy(distance, pioneer):

    energy_per_meter = get_drive_energy_per_meter(
        pioneer,
        TRAVEL_THROTTLE
    )

    return (
        distance * energy_per_meter
        + BATTERY_MARGIN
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


def get_next_leg_energy(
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

    return_distance = get_distance(
        target_x,
        target_y,
        base_x,
        base_y
    )

    round_trip_distance = (
        outbound_distance
        + return_distance
    )

    return (
        round_trip_distance,
        get_required_energy(
            round_trip_distance,
            pioneer
        )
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


def log_energy_measurement(
    operation,
    start_wh,
    end_wh,
    distance=None
):

    consumed_wh = start_wh - end_wh

    print(
        "ENERGY MEASUREMENT:",
        operation,
        "START:",
        round(start_wh, 3),
        "Wh",
        "END:",
        round(end_wh, 3),
        "Wh",
        "CONSUMED:",
        round(consumed_wh, 3),
        "Wh"
    )

    if distance is not None:

        print(
            "ENERGY DISTANCE:",
            operation,
            round(distance, 3),
            "m"
        )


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

    return_energy = get_return_energy(
        pioneer,
        base_x,
        base_y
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

    return_start_wh = pioneer.battery.wh()

    if not return_to_base(
        pioneer,
        base_x,
        base_y
    ):

        return_end_wh = pioneer.battery.wh()

        log_energy_measurement(
            "RETURN",
            return_start_wh,
            return_end_wh,
            return_distance
            - pioneer.nav.get_distance_to(
                base_x,
                base_y
            )
        )

        print("Battery recovery failed: base not reached")
        return False

    return_end_wh = pioneer.battery.wh()

    log_energy_measurement(
        "RETURN",
        return_start_wh,
        return_end_wh,
        return_distance
        - pioneer.nav.get_distance_to(
            base_x,
            base_y
        )
    )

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

    energy_per_meter = get_drive_energy_per_meter(
        pioneer,
        TRAVEL_THROTTLE
    )

    print(
        "Travel throttle:",
        TRAVEL_THROTTLE
    )

    print(
        "Drive energy:",
        round(energy_per_meter, 5),
        "Wh/m"
    )

    for attempt in range(MAX_RETURN_RECOVERIES):

        print(
            "Travel attempt:",
            attempt + 1,
            "of",
            MAX_RETURN_RECOVERIES
        )

        current_wh = pioneer.battery.wh()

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
            round(route_distance, 1),
            "m"
        )

        print(
            "Remaining route energy:",
            round(route_energy, 2),
            "Wh"
        )

        print(
            "Available battery:",
            round(current_wh, 2),
            "Wh"
        )

        if current_wh >= route_energy:

            print("Remaining route fits current battery")

        else:

            print("Remaining route exceeds current battery")

            next_leg_distance, next_leg_energy = get_next_leg_energy(
                pioneer,
                target_x,
                target_y,
                base_x,
                base_y
            )

            print(
                "Next stop round-trip distance:",
                round(next_leg_distance, 1),
                "m"
            )

            print(
                "Next stop round-trip energy:",
                round(next_leg_energy, 2),
                "Wh"
            )

            if current_wh < next_leg_energy:

                print("Next stop cannot be completed safely")

                if attempt + 1 >= MAX_RETURN_RECOVERIES:

                    print(
                        "Next stop cannot be completed "
                        "with a full battery"
                    )

                    return False

                if not recover_battery(
                    pioneer,
                    outpost_id,
                    base_x,
                    base_y
                ):

                    print("Battery recovery failed")

                    return False

                print(
                    "Battery recovered; "
                    "reassessing remaining route"
                )

                continue

            print(
                "Continuing to next stop; "
                "remaining route will be reassessed afterward"
            )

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
                    "Return reserve reached",
                    "Required:",
                    round(return_energy, 2),
                    "Available:",
                    round(current_wh, 2)
                )

                return True

            return False

        travel_start_wh = pioneer.battery.wh()

        travel_start_distance = pioneer.nav.get_distance_to(
            target_x,
            target_y
        )

        reached = travel_to_location(
            pioneer,
            target_x,
            target_y,
            abort_check=check_return_reserve
        )

        travel_end_wh = pioneer.battery.wh()

        travel_end_distance = pioneer.nav.get_distance_to(
            target_x,
            target_y
        )

        log_energy_measurement(
            "TRAVEL",
            travel_start_wh,
            travel_end_wh,
            travel_start_distance - travel_end_distance
        )

        if reached:

            current_wh = pioneer.battery.wh()

            return_energy = get_return_energy(
                pioneer,
                base_x,
                base_y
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

            if current_wh >= return_energy:

                print("Travel completed")

                return True

            print("Return reserve verification failed")

            reserve_state["triggered"] = True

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

            print("Travel failed: battery recovery failed")

            return False

        if attempt + 1 >= MAX_RETURN_RECOVERIES:

            print(
                "Travel failed: target could not be reached "
                "after battery recovery"
            )

            return False

        print(
            "Battery recovered; "
            "resuming travel to the same target"
        )

    return False
