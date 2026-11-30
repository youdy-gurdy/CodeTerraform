# ==========================================
# MINING POWER v1.0
# Battery management and charger discovery
# ==========================================

BATTERY_TARGET = 1.0
RETRY_INTERVAL = 10


def get_battery_chargers(outpost_id):
    """
    Find powered battery chargers at the specified outpost.

    Returns:
        List of powered charger IDs.
    """

    chargers = []

    try:

        outpost = get_component(outpost_id)

        if outpost is None:
            print("Outpost unavailable:", outpost_id)
            return chargers

        buildings = outpost.buildings("battery_charger")

        for building in buildings:

            charger_id = building.id
            powered = building.powered

            print(
                "Battery Charger:",
                charger_id,
                "Powered:",
                powered
            )

            if powered:
                chargers.append(charger_id)

    except Exception as error:

        print("Battery Charger Detection Error:", str(error))

    return chargers


def swap_batteries(pioneer, outpost_id):
    """
    Swap vehicle batteries using powered chargers.

    Returns:
        True when the battery target is reached.
    """

    print("Starting battery swap")

    while pioneer.battery.level() < BATTERY_TARGET:

        print(
            "Battery before swap:",
            round(pioneer.battery.level() * 100, 1),
            "%",
            pioneer.battery.wh(),
            "Wh"
        )

        chargers = get_battery_chargers(outpost_id)

        if not chargers:
            print("No powered battery chargers found")

        swapped = False

        for charger_id in chargers:

            result = pioneer.swap_batteries(
                charger_id,
                min_level=BATTERY_TARGET
            )

            print(
                "Battery swap:",
                charger_id,
                result.status,
                result.message
            )

            if result.status == "ok":

                print("Batteries swapped:", result.swapped_count)
                swapped = True
                break

            if result.status in (
                "no_op",
                "busy",
                "not_at_service_point",
                "no_compatible_battery",
                "insufficient_charged_batteries"
            ):
                continue

            print("Battery swap error:", result.status)

        if pioneer.battery.level() >= BATTERY_TARGET:

            print(
                "Battery swap completed:",
                round(pioneer.battery.level() * 100, 1),
                "%",
                pioneer.battery.wh(),
                "Wh"
            )

            return True

        if not swapped:
            print("No available fully charged batteries")

        print("Retrying in", RETRY_INTERVAL, "seconds")
        sleep(RETRY_INTERVAL)

    print("Battery already full")
    return True