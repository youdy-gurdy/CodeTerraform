# ==========================================
# SPRINKLER CONTROLLER v1.0
#
# DESIGN:
# - Detect the outpost containing this sprinkler.
# - Automatically detect a water tank in the same outpost.
# - Connect to the first available water tank.
# - Keep the sprinkler enabled.
# - Retry water connection periodically.
# ==========================================

CHECK_INTERVAL = 60


def get_local_outpost():

    network = get_component("outpost_network")

    if network is None:
        return None

    for outpost_ref in network.outposts():

        for machine_ref in outpost_ref.harvesting_machines():

            if machine_ref.id == self.id:
                return outpost_ref

    return None


def ensure_water_connection():

    water_in = self.water_in
    outpost_ref = get_local_outpost()

    if outpost_ref is None:
        return False

    water_tank_ids = []

    for ref in outpost_ref.buildings("liquid_tank"):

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
        return False

    if water_in.connected_id() != target_id:
        return False

    print("SPRINKLER WATER CONNECTED:", target_id)

    return True


# ==========================================
# MAIN
# ==========================================

while True:

    ensure_water_connection()

    if not self.is_enabled():

        result = self.set_enabled(True)

        if getattr(result, "status", None) == "ok":
            print("SPRINKLER ENABLED")

    sleep(CHECK_INTERVAL)