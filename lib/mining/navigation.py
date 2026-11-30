# ==========================================
# MINING NAVIGATION v1.0
# Vehicle navigation and base return
# ==========================================

THROTTLE = 0.5
ARRIVAL_DISTANCE = 2
POLL_INTERVAL = 5


def travel_to_mine(pioneer, mine_x, mine_y):
    """
    Travel to the mining site.

    Returns:
        start_wh, end_wh
    """

    print("Traveling to mining site")

    start_wh = pioneer.battery.wh()

    pioneer.nav.set_target(mine_x, mine_y)
    pioneer.nav.set_throttle(THROTTLE)

    while pioneer.nav.get_distance_to(mine_x, mine_y) > ARRIVAL_DISTANCE:

        print("Traveling:", pioneer.battery.wh(), "Wh")
        sleep(POLL_INTERVAL)

    pioneer.nav.brake()

    end_wh = pioneer.battery.wh()

    print("Mining site reached")
    print(
        "Outbound battery consumption:",
        round(start_wh - end_wh, 2),
        "Wh"
    )

    return start_wh, end_wh


def return_to_base(pioneer, base_x, base_y):
    """
    Return to the specified base coordinates.

    Returns:
        start_wh, end_wh
    """

    start_wh = pioneer.battery.wh()

    print("Returning to base")
    print("Return battery:", round(start_wh, 2), "Wh")

    pioneer.nav.set_target(base_x, base_y)
    pioneer.nav.set_throttle(THROTTLE)

    while pioneer.nav.get_distance_to(base_x, base_y) > ARRIVAL_DISTANCE:

        print("Returning:", pioneer.battery.wh(), "Wh")
        sleep(POLL_INTERVAL)

    pioneer.nav.brake()

    end_wh = pioneer.battery.wh()

    print("Base reached")
    print(
        "Return battery consumption:",
        round(start_wh - end_wh, 2),
        "Wh"
    )
    print("Return battery remaining:", round(end_wh, 2), "Wh")

    return start_wh, end_wh