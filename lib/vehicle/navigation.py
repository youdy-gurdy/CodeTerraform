# ==========================================
# VEHICLE NAVIGATION v1.0
# Vehicle navigation and base return
# ==========================================

THROTTLE = 0.5
ARRIVAL_DISTANCE = 2
POLL_INTERVAL = 5


def travel_to(pioneer, target_x, target_y):

    print("Traveling to target")

    start_wh = pioneer.battery.wh()

    pioneer.nav.set_target(target_x, target_y)
    pioneer.nav.set_throttle(THROTTLE)

    while pioneer.nav.get_distance_to(target_x, target_y) > ARRIVAL_DISTANCE:

        print("Traveling:", pioneer.battery.wh(), "Wh")
        sleep(POLL_INTERVAL)

    pioneer.nav.brake()

    end_wh = pioneer.battery.wh()

    print("Target reached")
    print("Travel consumption:", round(start_wh - end_wh, 2), "Wh")

    return start_wh, end_wh


def return_to_base(pioneer, base_x, base_y):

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
    print("Return consumption:", round(start_wh - end_wh, 2), "Wh")
    print("Battery remaining:", round(end_wh, 2), "Wh")

    return start_wh, end_wh
