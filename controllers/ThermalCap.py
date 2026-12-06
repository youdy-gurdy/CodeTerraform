# ==========================================
# THERMAL CAP CONTROLLER v1.1
#
# DESIGN:
# - Keep the steam outlet open for continuous storage.
# - Prevent chamber overpressure when downstream storage is blocked.
# ==========================================

TARGET_ID = "gas_tank_3"

THROTTLE = 1.0

RELIEF_OPEN_THRESHOLD = 0.90
RELIEF_CLOSE_THRESHOLD = 0.70

POLL_INTERVAL = 1


# ==========================================
# STEAM CONNECTION
# ==========================================

connection = self.steam_out.connect(TARGET_ID)

if connection.status != "ok":
    raise Exception("Steam output connection failed")


# ==========================================
# INITIALIZE
# ==========================================

tank = get_component(TARGET_ID)

result = self.set_throttle(THROTTLE)

if result.status != "ok":
    raise Exception("Failed to open steam outlet")


# ==========================================
# MONITOR
# ==========================================

relief = 0.0

while True:

    pressure = self.pressure()
    phase = self.phase()
    flow_rate = self.steam_out.flow_rate()
    stalled = self.is_stalled()
    overpressured = self.is_overpressured()

    tank_fill = tank.fill_pct()

    # Keep the steam outlet open
    throttle_result = self.set_throttle(THROTTLE)

    if throttle_result.status != "ok":
        raise Exception("Failed to set steam throttle")

    # Release excess steam when downstream flow is blocked
    if stalled and pressure >= RELIEF_OPEN_THRESHOLD:
        relief = 1.0

    elif pressure <= RELIEF_CLOSE_THRESHOLD:
        relief = 0.0

    relief_result = self.set_relief(relief)

    if relief_result.status != "ok":
        raise Exception("Failed to set relief valve")

    message = (
        "Phase: " + str(phase)
        + " | Pressure: " + str(round(pressure * 100, 1)) + "%"
        + " | Flow: " + str(round(flow_rate, 2)) + " t/h"
        + " | Tank: " + str(round(tank_fill * 100, 1)) + "%"
        + " | Stalled: " + str(stalled)
        + " | Overpressure: " + str(overpressured)
        + " | Relief: " + str(relief)
    )

    self.set_status(message)

    sleep(POLL_INTERVAL)
