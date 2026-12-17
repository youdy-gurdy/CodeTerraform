# ==========================================
# HEATER CONTROLLER v1.0
#
# DESIGN:
# - Connect to a steam tank in the same outpost when available.
# - Continue operation without steam.
# - Optimize power settings for each thermal state.
# - Cache and reapply the most efficient power setting.
# ==========================================

MIN_POWER = 1
MAX_POWER = 10

POWER_TEST_INTERVAL = 1
CONTROL_INTERVAL = 5

best_power_by_state = {}


def ensure_steam_connection():

    outpost = self.outpost
    steam_tank_ids = []

    for ref in outpost.buildings("gas_tank"):
        tank = get_component(ref.id)

        if tank.fluid() == "steam":
            steam_tank_ids.append(ref.id)

    connected_id = self.steam_in.connected_id()

    if connected_id in steam_tank_ids:
        return True

    if not steam_tank_ids:
        return False

    target_id = steam_tank_ids[0]

    result = self.steam_in.connect(target_id)

    if getattr(result, "status", None) != "ok":
        print(
            "Steam connection failed:",
            getattr(result, "message", result)
        )
        return False

    if self.steam_in.connected_id() != target_id:
        print("Steam connection verification failed")
        return False

    print("Steam connected:", target_id)
    return True


while True:

    ensure_steam_connection()

    thermal_state = self.thermal_state()

    if thermal_state not in best_power_by_state:

        best_power = MIN_POWER
        best_efficiency = 0

        for power in range(MIN_POWER, MAX_POWER + 1):

            self.set_power(power)
            sleep(POWER_TEST_INTERVAL)

            efficiency = self.efficiency()

            if efficiency > best_efficiency:
                best_power = power
                best_efficiency = efficiency

        best_power_by_state[thermal_state] = best_power

        print(
            thermal_state,
            ":",
            best_power,
            "(",
            best_efficiency,
            "%)"
        )

    self.set_power(best_power_by_state[thermal_state])

    sleep(CONTROL_INTERVAL)