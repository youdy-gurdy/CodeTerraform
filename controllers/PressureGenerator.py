# ==========================================
# PRESSURE GENERATOR CONTROLLER v1.1
#
# DESIGN:
# - Connect to a water tank in the same outpost when available.
# - Continue operation without water or a water tank.
# - Synchronize with the current resonance window.
# - Attempt synchronization only once per sweep.
# ==========================================

POLL_INTERVAL = 1


# ==========================================
# CONNECTION
# ==========================================

def ensure_water_connection():

    water_in = getattr(self, "water_in", None)

    if water_in is None:
        return False

    outpost = self.outpost
    water_tank_ids = []

    # Normal liquid tanks
    for ref in outpost.buildings("liquid_tank"):

        tank = get_component(ref.id)

        if tank is None:
            continue

        if tank.fluid() == "water":
            water_tank_ids.append(ref.id)

    # Large liquid tanks
    for ref in outpost.buildings("bulk_liquid_reservoir"):

        tank = get_component(ref.id)

        if tank is None:
            continue

        if tank.fluid() == "water":
            water_tank_ids.append(ref.id)

    connected_id = water_in.connected_id()

    if connected_id in water_tank_ids:
        return True

    if not water_tank_ids:
        return False

    target_id = water_tank_ids[0]

    result = water_in.connect(target_id)

    if getattr(result, "status", None) != "ok":
        print(
            "Water connection failed:",
            getattr(result, "message", result)
        )
        return False

    if water_in.connected_id() != target_id:
        print("Water connection verification failed")
        return False

    print("Water connected:", target_id)
    return True


# ==========================================
# MAIN
# ==========================================

previous_gauge = None
sync_attempted = False

while True:

    ensure_water_connection()

    # Read the current synchronization window.
    window_low = self.next_window_low()
    window_high = self.next_window_high()

    # Read the gauge in the same loop.
    gauge = self.gauge()

    # Detect the beginning of the next sweep.
    if previous_gauge is not None and gauge < previous_gauge:
        sync_attempted = False

    previous_gauge = gauge

    # Synchronize only once per sweep.
    if (
        not sync_attempted
        and window_low <= gauge <= window_high
    ):

        sync_attempted = True

        result = self.sync()

        if result.status == "ok":
            print(
                "Synchronization successful:",
                gauge,
                "| Efficiency:",
                self.efficiency()
            )
        else:
            print(
                "Synchronization failed:",
                result.message
            )

    sleep(POLL_INTERVAL)