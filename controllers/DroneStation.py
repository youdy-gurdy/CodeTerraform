# ==========================================
# DRONE STATION CONTROLLER
#
# DESIGN:
# - Start the shared Drone Depot Controller.
# ==========================================

from transport.drone.depot.controller import DroneDepotController


controller = DroneDepotController(
    station=self,
    comms=get_component("comms"),
    sleep_fn=sleep,
    poll_interval=5,
)


controller.run()
