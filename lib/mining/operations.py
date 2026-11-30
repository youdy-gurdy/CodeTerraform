# ==========================================
# MINING OPERATIONS v1.0
# Resource extraction management
# ==========================================

BATTERY_MARGIN = 20  # Wh

DRIVE_WH_PER_METER = 0.1364
MINING_WH_PER_OPERATION = 5.04


def mine_resources(pioneer, base_x, base_y):
    """
    Perform mining until the return energy reserve
    or cargo capacity limit is reached.

    Returns:
        mined, start_wh, end_wh
    """

    mined = 0
    start_wh = pioneer.battery.wh()

    print("Starting resource mining")

    while True:

        current_wh = pioneer.battery.wh()

        return_distance = pioneer.nav.get_distance_to(
            base_x,
            base_y
        )

        return_energy = return_distance * DRIVE_WH_PER_METER

        required_energy = (
            return_energy
            + BATTERY_MARGIN
            + MINING_WH_PER_OPERATION
        )

        if current_wh < required_energy:

            print("Battery reserve reached")
            print("Battery remaining:", round(current_wh, 2), "Wh")
            print("Return energy:", round(return_energy, 2), "Wh")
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