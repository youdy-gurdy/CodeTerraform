# ==========================================
# SUPPLY DOCK CONTROLLER v1.0
#
# DESIGN:
# - Run the shared Supply Dock Controller.
# ==========================================

from supply_dock.controller import SupplyDockController


# ==========================================
# CONTROLLER
# ==========================================

controller = SupplyDockController(
    dock=self,
    comms=get_component("comms"),
    sleep_fn=sleep,
    poll_interval=5,
)


# ==========================================
# MAIN
# ==========================================

controller.run()