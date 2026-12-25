# ==========================================
# OXYGEN GENERATOR CONTROLLER v1.1
#
# DESIGN:
# - Connect to a water tank in the same outpost when available.
# - Continue operation without water.
# - Adjust CO2 intake to the optimal atmospheric level.
# - Dump carbon waste when it reaches the optimal 50-60 range.
# ==========================================

POLL_INTERVAL = 1

WASTE_DUMP_MIN = 50
WASTE_DUMP_MAX = 60


# ==========================================
# COMPONENTS
# ==========================================

atmosphere = get_component("atmosphere")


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

while True:

    ensure_water_connection()

    co2_level = atmosphere.get_co2()
    target_intake = co2_level / 10

    intake_result = self.set_intake(target_intake)

    if intake_result.status != "ok":

        print(
            "CO2 intake failed:",
            intake_result.message
        )

    waste = self.waste()

    if WASTE_DUMP_MIN <= waste <= WASTE_DUMP_MAX:

        result = self.dump_waste()

        if result.status == "ok":

            print(
                "Waste dumped:",
                waste,
                "| Penalty:",
                result.penalty
            )

        else:

            print(
                "Waste dump failed:",
                result.message
            )

    sleep(POLL_INTERVAL)