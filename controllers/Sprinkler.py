# ==========================================
# WATER PUMP CONTROLLER v1.0
#
# DESIGN:
# - Stop pumping when the connected tank is nearly full.
# - Resume pumping when storage capacity is available.
# ==========================================

TARGET_ID = "liquid_tank_46"

THROTTLE = 1.0
STOP_THRESHOLD = 0.95
RESTART_THRESHOLD = 0.70

POLL_INTERVAL = 5


# ==========================================
# CONNECTION
# ==========================================

connection = self.water_out.connect(TARGET_ID)

if connection.status != "ok":
    raise Exception("Water output connection failed")


# ==========================================
# INITIALIZE
# ==========================================

tank = get_component(TARGET_ID)

pumping = tank.fill_pct() < STOP_THRESHOLD

result = self.set_throttle(
    THROTTLE if pumping else 0.0
)

if result.status != "ok":
    raise Exception("Failed to set pump throttle")


# ==========================================
# MONITOR
# ==========================================

while True:

    fill = tank.fill_pct()

    if fill >= STOP_THRESHOLD:
        pumping = False

    elif fill <= RESTART_THRESHOLD:
        pumping = True

    target_throttle = THROTTLE if pumping else 0.0

    result = self.set_throttle(target_throttle)

    if result.status != "ok":
        raise Exception("Failed to set pump throttle")

    rate = self.pump_rate()
    stalled = self.is_stalled()

    self.set_status(
        "Tank: " + str(round(fill * 100, 1)) + "%"
        + " | Water flow: " + str(round(rate, 2)) + " t/h"
        + " | Pumping: " + str(pumping)
        + " | Stalled: " + str(stalled)
    )

    sleep(POLL_INTERVAL)
