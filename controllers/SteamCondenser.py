# ==========================================
# STEAM CONDENSER CONTROLLER
# ==========================================

MONITOR_ID = "gas_tank_13"
OUTPUT_ID = "bulk_liquid_reservoir_15"

ON_THRESHOLD = 0.50
OFF_THRESHOLD = 0.80

ON_THROTTLE = 1.0
OFF_THROTTLE = 0.0

monitor = get_component(MONITOR_ID)
output = get_component(OUTPUT_ID)

if monitor is None:
    print("ERROR: Monitor tank not found:", MONITOR_ID)
    self.set_throttle(OFF_THROTTLE)

elif output is None:
    print("ERROR: Output tank not found:", OUTPUT_ID)
    self.set_throttle(OFF_THROTTLE)

else:
    # Connect both sides once
    steam_result = self.steam_in.connect(MONITOR_ID)
    water_result = self.water_out.connect(OUTPUT_ID)

    print("Steam input:", steam_result.status)
    print("Water output:", water_result.status)

    if steam_result.status != "ok" or water_result.status != "ok":
        self.set_throttle(OFF_THROTTLE)
        print("ERROR: Connection failed")

    else:
        condenser_on = False
        last_target = None

        while True:
            fill = output.fill_pct()
            fluid = monitor.fluid()

            # Hysteresis based on the output water tank.
            if condenser_on:
                if fill >= OFF_THRESHOLD:
                    condenser_on = False
            else:
                if fluid == "steam" and fill <= ON_THRESHOLD:
                    condenser_on = True

            target = (
                ON_THROTTLE
                if condenser_on
                else OFF_THROTTLE
            )

            # Change throttle only when the target changes
            if target != last_target:
                result = self.set_throttle(target)

                if result.status == "ok":
                    last_target = target

                    print(
                        "Condenser:",
                        "ON" if target > 0 else "OFF",
                        "| Water tank:",
                        round(fill * 100, 1),
                        "%",
                        "| Fluid:",
                        fluid
                    )
                else:
                    print("Throttle failed:", result.message)

            # Keep monitoring
