# ==========================================
# CONSTRUCTION POWER v1.0
# Battery reserve and recovery
# ==========================================

from vehicle.power import swap_batteries

from .navigation import (
    travel_to_location,
    return_to_base,
)


DRIVE_WH_PER_METER = 0.1364
BATTERY_MARGIN = 20
ARRIVAL_DISTANCE = 2


def get_return_distance(x, y, base_x, base_y):

    dx = x - base_x
    dy = y - base_y

    return (dx * dx + dy * dy) ** 0.5


def recover_battery(
    pioneer,
    outpost_id,
    base_x,
    base_y
):

    print("=== BATTERY RECOVERY ===")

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
    outpost_id
):

    while True:

        outbound_distance = pioneer.nav.get_distance_to(
            target_x,
            target_y
        )

        return_distance = get_return_distance(
            target_x,
            target_y,
            base_x,
            base_y
        )

        required_energy = (
            outbound_distance + return_distance
        ) * DRIVE_WH_PER_METER + BATTERY_MARGIN

        current_wh = pioneer.battery.wh()

        print(
            "Outbound distance:",
            round(outbound_distance, 1)
        )

        print(
            "Return distance:",
            round(return_distance, 1)
        )

        print(
            "Required energy:",
            round(required_energy, 2),
            "Wh"
        )

        print(
            "Current battery:",
            round(current_wh, 2),
            "Wh"
        )

        if current_wh < required_energy:

            print("Battery reserve insufficient")

            if not recover_battery(
                pioneer,
                outpost_id,
                base_x,
                base_y
            ):
                return False

            continue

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

        return_energy = (
            actual_return_distance * DRIVE_WH_PER_METER
            + BATTERY_MARGIN
        )

        current_wh = pioneer.battery.wh()

        print(
            "Arrival battery:",
            round(current_wh, 2),
            "Wh"
        )

        print(
            "Return reserve:",
            round(return_energy, 2),
            "Wh"
        )

        if current_wh < return_energy:

            print("Insufficient return reserve after travel")

            if not recover_battery(
                pioneer,
                outpost_id,
                base_x,
                base_y
            ):
                return False

            continue

        return True