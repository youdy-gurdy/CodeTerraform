# ==========================================
# MINING OPERATIONS v1.2
# Resource extraction with drill-specific power estimates
# ==========================================

from transport.pioneer.navigation import get_drive_energy_multiplier


BATTERY_MARGIN = 20  # Wh

DRIVE_WH_PER_METER = 0.1364

DRILL_POWER_BY_HARDNESS = {
    1: 10,
    3: 20,
    4: 30,
}

MINERAL_BASE_MINUTES = {
    "iron_ore": 15,
    "silicon": 15,
    "lead_ore": 18,
    "titanium": 20,
    "cobalt": 20,
    "rare_earth": 25,
    "rare_earth_ore": 25,
    "rare_earth_core": 25,
    "neutronium": 30,
    "neutronium_ore": 30,
}


def get_drill_power_w(drill):

    hardness = drill.hardness_limit()

    power = DRILL_POWER_BY_HARDNESS.get(hardness)

    if power is None:
        raise RuntimeError(
            "Unsupported drill hardness limit: " + str(hardness)
        )

    return power


def get_mining_energy_per_operation(pioneer, item_id=None):

    # Read the current module reference for every estimate.
    drill = pioneer.drill

    power_w = get_drill_power_w(drill)
    speed_multiplier = drill.speed_multiplier()

    # Unknown targets use the longest documented mining duration.
    base_minutes = MINERAL_BASE_MINUTES.get(
        item_id,
        30
    )

    # Use standard purity (1.0) as the conservative estimate.
    purity = 1.0

    mining_minutes = (
        base_minutes
        * speed_multiplier
        / purity
    )

    energy_wh = power_w * mining_minutes / 60.0

    return energy_wh


def mine_resources(pioneer, base_x, base_y, item_id=None):
    """
    Perform mining until the return energy reserve
    or cargo capacity limit is reached.

    Energy estimates assume standard site purity.

    Returns:
        mined, start_wh, end_wh
    """

    mined = 0
    start_wh = pioneer.battery.wh()

    print("Starting resource mining")

    drill = pioneer.drill

    print("Drill hardness limit:", drill.hardness_limit())
    print("Drill power:", get_drill_power_w(drill), "W")
    print("Drill speed multiplier:", drill.speed_multiplier())

    drive_multiplier = get_drive_energy_multiplier(pioneer)

    print("Drive energy multiplier:", drive_multiplier)

    if item_id is not None:
        print("Mining resource:", item_id)
    else:
        print("Mining resource: unknown (conservative 30-minute estimate)")

    mining_energy = get_mining_energy_per_operation(
        pioneer,
        item_id
    )

    print(
        "Estimated mining energy per operation:",
        round(mining_energy, 2),
        "Wh"
    )

    while True:

        current_wh = pioneer.battery.wh()

        return_distance = pioneer.nav.get_distance_to(
            base_x,
            base_y
        )

        return_energy = (
            return_distance
            * DRIVE_WH_PER_METER
            * drive_multiplier
        )

        required_energy = (
            return_energy
            + BATTERY_MARGIN
            + mining_energy
        )

        if current_wh < required_energy:

            print("Battery reserve reached")
            print("Battery remaining:", round(current_wh, 2), "Wh")
            print("Return energy:", round(return_energy, 2), "Wh")
            print("Mining energy:", round(mining_energy, 2), "Wh")
            print("Required energy:", round(required_energy, 2), "Wh")
            break

        if pioneer.cargo.full():

            print("Cargo full")
            break

        result = pioneer.drill.mine()

        if result.status != "ok":

            print(
                "Mining stopped:",
                result.status,
                result.message
            )

            break

        mined += 1

        print(
            "Mining:",
            mined,
            "| Battery:",
            round(pioneer.battery.wh(), 2),
            "Wh",
            "| Return distance:",
            round(return_distance, 1),
            "m"
        )

    end_wh = pioneer.battery.wh()

    print("Mining operations completed:", mined)
    print(
        "Mining battery consumption:",
        round(start_wh - end_wh, 2),
        "Wh"
    )

    return mined, start_wh, end_wh
