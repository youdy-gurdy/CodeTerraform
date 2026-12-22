# ==========================================
# CONSTRUCTION POWER v1.6
# Battery recovery and measured energy logging
# ==========================================

from transport.pioneer.power import swap_batteries
from transport.pioneer.navigation import get_drive_energy_multiplier

from .navigation import (
    travel_to_location,
    return_to_base,
)


DRIVE_WH_PER_METER = 0.1364
BATTERY_MARGIN = 20
MAX_RETURN_RECOVERIES = 2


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

    multiplier = get_drive_energy_multiplier(pioneer)

    print(
        "Drive energy multiplier:",
        multiplier
    )

    for attempt in range(MAX_RETURN_RECOVERIES):

        print(
            "Travel attempt:",
            attempt + 1,
            "of",
            MAX_RETURN_RECOVERIES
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

            print("Travel completed")

            return True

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
