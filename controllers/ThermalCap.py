# ==========================================
# THERMAL CAP CONTROLLER v1.0
#
# DESIGN:
# - Prioritize tank storage and prevent chamber overpressure.
# ==========================================

TARGET_ID = "gas_tank_1"

THROTTLE = 1.0
RELIEF_OPEN_THRESHOLD = 0.90
RELIEF_CLOSE_THRESHOLD = 0.70
POLL_INTERVAL = 5


# ==========================================
# STEAM CONNECTION
# ==========================================

connection = self.steam_out.connect(TARGET_ID)

if connection.status != "ok":
    raise Exception("Steam output connection failed")


# ==========================================
# THROTTLE
# ==========================================

result = self.set_throttle(THROTTLE)

if result.status != "ok":
    raise Exception("Failed to set steam throttle")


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

    if stalled and pressure >= RELIEF_OPEN_THRESHOLD:
        relief = 1.0

    elif not stalled or pressure <= RELIEF_CLOSE_THRESHOLD:
        relief = 0.0

    relief_result = self.set_relief(relief)

    if relief_result.status != "ok":
        raise Exception("Failed to set relief valve")

    message = (
        "Phase: " + str(phase)
        + " | Pressure: " + str(round(pressure * 100, 1)) + "%"
        + " | Flow: " + str(round(flow_rate, 2)) + " t/h"
        + " | Stalled: " + str(stalled)
        + " | Overpressure: " + str(overpressured)
        + " | Relief: " + str(relief)
    )

    self.set_status(message)

    sleep(POLL_INTERVAL)
