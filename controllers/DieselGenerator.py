# ==========================================
# DIESEL GENERATOR CONTROLLER v1.0
#
# DESIGN:
# - Draw oil from the configured supply tank.
# - Monitor a separate reserve tank.
# - Force maximum generation when reserve oil is high.
# - Start when battery reserve is running low.
# - Adjust output to cover demand and recharge batteries.
# - Stop after battery charge reaches the target level.
# - Keep the controller running continuously.
# ==========================================

# ==========================================
# CONFIGURATION
# ==========================================

# Oil supplied directly to the generator.
OIL_SUPPLY_TANK_ID = "liquid_tank_4"

# Separate tank monitored for reserve oil.
RESERVE_OIL_TANK_ID = "liquid_tank_5"

MAX_OUTPUT_W = 700.0
CHARGE_SURPLUS_W = 100.0

RESERVE_OIL_FORCE_START_THRESHOLD = 0.80

START_SOC = 0.25
START_REMAINING_HOURS = 5.0

STOP_SOC = 0.80
STOP_CONFIRMATIONS = 6

POLL_INTERVAL = 5


# ==========================================
# OIL TANKS
# ==========================================

oil_supply_tank = get_component(
    OIL_SUPPLY_TANK_ID
)

reserve_oil_tank = get_component(
    RESERVE_OIL_TANK_ID
)

connection = self.oil_in.connect(
    OIL_SUPPLY_TANK_ID
)

if connection.status != "ok":
    raise Exception("Oil supply tank connection failed")


# ==========================================
# POWER CONTROL
# ==========================================

power = get_component("power_control")

grid = power.grid(self.id)

if grid is None:
    raise Exception("Generator is not connected to a power grid")


# ==========================================
# INITIALIZE
# ==========================================

running = self.throttle() > 0.0
stop_counter = 0


# ==========================================
# CONTROL LOOP
# ==========================================

while True:

    grid = power.grid(self.id)

    if grid is None:
        self.set_throttle(0.0)
        raise Exception("Generator power grid not found")

    # --------------------------------------
    # RESERVE OIL MONITORING
    # --------------------------------------

    reserve_oil_fill = reserve_oil_tank.fill_pct()

    force_run = (
        reserve_oil_fill
        >= RESERVE_OIL_FORCE_START_THRESHOLD
    )

    # --------------------------------------
    # POWER BALANCE
    # --------------------------------------

    oil_generated = 0.0

    for member in grid.members:

        if member.type_id == "oil_generator":
            oil_generated += member.generated

    base_generated = grid.generated - oil_generated
    base_net = base_generated - grid.consumed

    deficit = max(0.0, -base_net)

    # --------------------------------------
    # BATTERY STATUS
    # --------------------------------------

    stored = grid.stored
    capacity = grid.capacity

    if capacity > 0:

        soc = stored / capacity

        if deficit > 0:
            remaining_hours = stored / deficit
        else:
            remaining_hours = 999999.0

    else:

        soc = 0.0
        remaining_hours = 0.0

    # --------------------------------------
    # START / STOP DECISION
    # --------------------------------------

    if force_run:

        running = True
        stop_counter = 0

    elif not running:

        if deficit > 0 and (
            capacity <= 0
            or soc <= START_SOC
            or remaining_hours <= START_REMAINING_HOURS
        ):
            running = True
            stop_counter = 0

    else:

        if capacity > 0 and soc >= STOP_SOC:
            stop_counter += 1
        else:
            stop_counter = 0

        if stop_counter >= STOP_CONFIRMATIONS:
            running = False
            stop_counter = 0

    # --------------------------------------
    # THROTTLE CONTROL
    # --------------------------------------

    if force_run:

        target_output = MAX_OUTPUT_W

    elif running:

        target_output = deficit

        if capacity > 0 and soc < STOP_SOC:
            target_output += CHARGE_SURPLUS_W

    else:

        target_output = 0.0

    target_output = min(
        MAX_OUTPUT_W,
        max(0.0, target_output)
    )

    target_throttle = target_output / MAX_OUTPUT_W

    result = self.set_throttle(target_throttle)

    if result.status != "ok":
        raise Exception("Failed to set generator throttle")

    # --------------------------------------
    # STATUS
    # --------------------------------------

    actual_output = self.power_output()
    oil_rate = self.oil_consumption()

    self.set_status(
        "State: " + ("Running" if running else "Standby")
        + " | Force run: " + str(force_run)
        + " | Supply: " + OIL_SUPPLY_TANK_ID
        + " | Reserve: " + RESERVE_OIL_TANK_ID
        + " " + str(round(reserve_oil_fill * 100, 1)) + "%"
        + " | Base net: " + str(round(base_net, 1)) + " W"
        + " | Battery: " + str(round(soc * 100, 1)) + "%"
        + " | Remaining: " + str(round(remaining_hours, 1)) + " h"
        + " | Throttle: "
        + str(round(target_throttle * 100, 1)) + "%"
        + " | Output: " + str(round(actual_output, 1)) + " W"
        + " | Oil: " + str(round(oil_rate, 2)) + " t/h"
    )

    sleep(POLL_INTERVAL)
