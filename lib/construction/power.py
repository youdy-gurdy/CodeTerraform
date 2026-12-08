# ==========================================
# CONSTRUCTION POWER v1.2
# Battery-aware route execution and recovery
# ==========================================

from vehicle.power import swap_batteries

from .navigation import (
    travel_to_location,
    return_to_base,
)


DRIVE_WH_PER_METER = 0.1364
BATTERY_MARGIN = 20
MAX_TRAVEL_ATTEMPTS = 2


def get_required_energy(distance):

    return (
        distance * DRIVE_WH_PER_METER
        + BATTERY_MARGIN
    )


def get_return_energy(pioneer, base_x, base_y):

    return_distance = pioneer.nav.get_distance_to(
        base_x,
        base_y
    )

    return get_required_energy(return_distance)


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
        return_distance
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

    # Use the path-distance triangle inequality:
    # target-to-base is bounded by target-to-current
    # plus current-to-base.
    required_distance = (
        outbound_distance * 2
        + current_return_distance
    )

    required_energy = get_required_energy(
        required_distance
    )

    current_wh = pioneer.battery.wh()

    print(
        "Next leg distance estimate:",
        round(required_distance, 1)
    )

    print(
        "Next leg energy required:",
        round(required_energy, 2),
        "Wh"
    )

    print(
        "Current battery:",
        round(current_wh, 2),
        "Wh"
    )

    return current_wh >= required_energy


def travel_with_reserve(
    pioneer,
    target_x,
    target_y,
    base_x,
    base_y,
    outpost_id,
    remaining_stops=None
):

    # remaining_stops is retained for caller compatibility.
    # Safety is evaluated one destination at a time using live navigation.

    for attempt in range(MAX_TRAVEL_ATTEMPTS):

        if not can_complete_next_leg(
            pioneer,
            target_x,
            target_y,
            base_x,
            base_y
        ):

            print("Next leg exceeds available battery")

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

                print("Next leg cannot be completed with a full battery")
                return False

        reserve_state = {
            "triggered": False,
        }

        def check_return_reserve():

            return_distance = pioneer.nav.get_distance_to(
                base_x,
                base_y
            )

            required_energy = get_required_energy(
                return_distance
            )

            current_wh = pioneer.battery.wh()

            if current_wh <= required_energy:

                reserve_state["triggered"] = True

                print(
                    "Travel interrupted: return reserve reached",
                    "Required:",
                    round(required_energy, 2),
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

            return_distance = pioneer.nav.get_distance_to(
                base_x,
                base_y
            )

            current_wh = pioneer.battery.wh()

            return_energy = get_required_energy(
                return_distance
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
                return True

            print("Return reserve verification failed")

            recover_battery(
                pioneer,
                outpost_id,
                base_x,
                base_y
            )

            return False

        if not reserve_state["triggered"]:

            print("Navigation failed before reaching target")

            recover_battery(
                pioneer,
                outpost_id,
                base_x,
                base_y
            )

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
