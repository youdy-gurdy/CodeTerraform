# ==========================================
# OIL PUMP CONTROLLER v1.0
#
# DESIGN:
# - Connect the pump to the oil storage tank.
# - Control oil production based on tank capacity and well activity.
# - Stop pumping when the storage tank is sufficiently full.
# ==========================================

TANK_ID = "bulk_liquid_reservoir_12"

PUMP_THROTTLE = 1.0

STOP_THRESHOLD = 0.90
START_THRESHOLD = 0.70

POLL_INTERVAL = 5


# ==========================================
# INITIALIZE
# ==========================================

tank = get_component(TANK_ID)

connection = self.oil_out.connect(TANK_ID)

if connection.status != "ok":
    raise Exception("Oil output connection failed")

pumping = False


# ==========================================
# CONTROL LOOP
# ==========================================

while True:

    tank_fill = tank.fill_pct()
    well_active = self.well_active()

    if not well_active:
        pumping = False

    elif tank_fill >= STOP_THRESHOLD:
        pumping = False

    elif tank_fill <= START_THRESHOLD:
        pumping = True

    throttle = PUMP_THROTTLE if pumping else 0.0

    result = self.set_throttle(throttle)

    if result.status != "ok":
        raise Exception("Failed to set oil pump throttle")

    pump_rate = self.pump_rate()
    stalled = self.is_stalled()

    message = (
        "Well: " + ("Active" if well_active else "Dormant")
        + " | Tank: " + str(round(tank_fill * 100, 1)) + "%"
        + " | Pump: " + str(round(throttle * 100, 0)) + "%"
        + " | Rate: " + str(round(pump_rate, 2)) + " t/h"
        + " | Stalled: " + str(stalled)
    )

    self.set_status(message)

    sleep(POLL_INTERVAL)