# ==========================================
# FUEL ASSEMBLER CONTROLLER v1.0
#
# DESIGN:
# - Execute production through the shared controller.
# - Delegate Fuel Assembler operations to its adapter.
# ==========================================

from production.controller import ProductionController
from production.core.machine import FuelAssemblerAdapter


# ==========================================
# COMPONENTS
# ==========================================

comms = get_component("comms")
clock = get_component("clock")


# ==========================================
# MACHINE ADAPTER
# ==========================================

machine = FuelAssemblerAdapter(self)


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