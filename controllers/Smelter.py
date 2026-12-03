# ==========================================
# SMELTER CONTROLLER v1.0
#
# DESIGN:
# - Execute production through the shared controller.
# - Delegate Smelter-specific operations to its adapter.
# - Recover orphan production and delivery state automatically.
# ==========================================

from production.controller import ProductionController
from production.core.machine import SmelterAdapter


# ==========================================
# COMPONENTS
# ==========================================

comms = get_component("comms")
clock = get_component("clock")


# ==========================================
# MACHINE ADAPTER
# ==========================================

machine = SmelterAdapter(self)


# ==========================================
# PRODUCTION CONTROLLER
# ==========================================

controller = ProductionController(
    machine=machine,
    comms=comms,
    clock=clock,
    sleep_fn=sleep,
    poll_interval=1,
    status_interval=10,
    busy_retry_cycles=5,
)


# ==========================================
# MAIN
# ==========================================

controller.run()
