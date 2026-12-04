# ==========================================
# PRODUCTION
# PRODUCTION CONTROLLER v1.2
#
# DESIGN:
# - Manage the common production lifecycle.
# - Delegate machine-specific operations to adapters.
# - Automatically adopt and clear orphaned machine state.
# ==========================================

from production.utils.slot import (
    slot_total,
    slot_item_summary,
)

from production.utils.communication import (
    send_message as shared_send_message,
    send_result as shared_send_result,
)

from production.logistics.delivery import deliver_buffer


class ProductionController:

    def __init__(
        self,
        machine,
        comms,
        clock,
        sleep_fn,
        poll_interval=1,
        status_interval=10,
        busy_retry_cycles=5,
    ):

        self.machine = machine
        self.comms = comms
        self.clock = clock
        self.sleep_fn = sleep_fn

        self.machine_id = machine.machine_id()
        self.outpost_id = machine.outpost_id()

        self.command_channel = (
            "production.command." + self.machine_id
        )
        self.result_channel = "production.result"
        self.status_channel = "production.status"

        self.poll_interval = poll_interval
        self.status_interval = status_interval
        self.busy_retry_cycles = busy_retry_cycles

        self.active_request = None
        self.orphan_state = None
        self.cycle = 0

        self.transfer_retry_state = {}

    def get_time(self):
        return self.clock.tick()

    def send_message(self, channel, value):

        return shared_send_message(
            self.comms,
            channel,
            value
        )

    def send_result(
        self,
        request_id,
        status,
        message,
        recipe_id=None,
        details=None
    ):

        return shared_send_result(
            self.comms,
            self.machine_id,
            self.outpost_id,
            self.result_channel,
            request_id,
            status,
            message,
            recipe_id,
            details
        )

    def get_input_state(self):
        return self.machine.get_input_state()

    def input_total(self):
        return self.get_input_state()["count"]

    def get_buffers(self):
        return self.machine.get_output_buffers()

    def buffer_total(self, buffer):
        return slot_total(buffer["slot"])

    def all_buffers_empty(self):

        for buffer in self.get_buffers():

            if self.buffer_total(buffer) > 0:
                return False

        return True

    def get_main_buffer(self):

        for buffer in self.get_buffers():

            if buffer["type"] == "main":
                return buffer

        return None

    def has_byproduct_buffer(self):

        for buffer in self.get_buffers():

            if buffer["type"] == "byproduct":
                return True

        return False

    def get_main_output_items(self):

        main_buffer = self.get_main_buffer()

        if main_buffer is None:
            return {}

        return slot_item_summary(
            main_buffer["slot"]
        )

    def get_main_output_total(self):

        main_buffer = self.get_main_buffer()

        if main_buffer is None:
            return 0

        return slot_total(
            main_buffer["slot"]
        )

    def get_byproduct_total(self):

        for buffer in self.get_buffers():

            if buffer["type"] == "byproduct":
                return slot_total(buffer["slot"])

        return 0

    def adopt_orphan_state(self, reason):

        if self.active_request is not None:
            return

        if self.orphan_state is not None:
            return

        running = self.machine.is_running()
        input_count = self.input_total()

        output_counts = {
            buffer["type"]: self.buffer_total(buffer)
            for buffer in self.get_buffers()
        }

        total_output = sum(output_counts.values())

        if not (
            running
            or input_count > 0
            or total_output > 0
        ):
            return

        recipe_id, output_item = (
            self.machine.get_current_recipe_info()
        )

        self.orphan_state = {
            "reason": reason,
            "recipe_id": recipe_id,
            "output_item": output_item,
            "started_time": self.get_time(),
            "delivered_items": {},
        }

        print("ORPHAN STATE ADOPTED:")
        print("REASON:", reason)
        print("RUNNING:", running)
        print("RECIPE:", recipe_id)
        print("OUTPUT ITEM:", output_item)
        print("INPUT:", input_count)
        print("OUTPUTS:", output_counts)

    def recover_orphan_inputs(self):

        if self.orphan_state is None:
            return

        if self.active_request is not None:
            return

        if self.machine.is_running():
            return

        if self.machine.get_progress() != 0:
            return

        if not self.all_buffers_empty():
            return

        input_state = self.get_input_state()

        if (
            input_state["count"] <= 0
            and not input_state["items"]
        ):
            return

        result = self.machine.recover_stale_inputs()
        status = result.get("status")
        message = result.get("message")

        previous_status = self.orphan_state.get(
            "input_recovery_status"
        )

        self.orphan_state["input_recovery_status"] = status
        self.orphan_state["input_recovery_message"] = message

        if "missing_fluids" in result:
            self.orphan_state["missing_fluids"] = (
                result["missing_fluids"]
            )
        else:
            self.orphan_state.pop(
                "missing_fluids",
                None
            )

        if status == previous_status:
            return

        if status == "retained":
            print("ORPHAN INPUTS RETAINED:", message)

        elif status == "cleared":
            print("ORPHAN INPUTS CLEARED:", message)

        elif status == "fluid_waiting":

            print("ORPHAN INPUTS WAITING FOR FLUID:")
            print("MESSAGE:", message)
            print(
                "MISSING FLUIDS:",
                result.get("missing_fluids", {})
            )

        else:
            print("ORPHAN INPUT RECOVERY BLOCKED:", message)

    def check_orphan_completion(self):

        if self.orphan_state is None:
            return

        if not self.machine.is_completion_ready():
            return

        print("ORPHAN ACTIVITY COMPLETED:")
        print("REASON:", self.orphan_state["reason"])
        print("RECIPE:", self.orphan_state["recipe_id"])
        print(
            "DELIVERED ITEMS:",
            self.orphan_state["delivered_items"]
        )

        self.orphan_state = None

    def deliver_outputs(self):

        if self.machine.is_running():
            return

        buffers = self.get_buffers()

        for buffer in buffers:

            buffer_type = buffer["type"]
            slot = buffer["slot"]

            if slot_total(slot) <= 0:
                continue

            delivered_by_item = deliver_buffer(
                self.machine_id,
                self.outpost_id,
                buffer_type,
                slot,
                self.transfer_retry_state,
                self.cycle,
                self.busy_retry_cycles
            )

            if not delivered_by_item:
                break

            if self.active_request is not None:

                if buffer_type == "main":

                    request_item = (
                        self.active_request["output_item"]
                    )

                    request_delivered = (
                        delivered_by_item.get(
                            request_item,
                            0
                        )
                    )

                    if request_delivered > 0:

                        self.active_request[
                            "delivered_count"
                        ] += request_delivered

                        print(
                            "MAIN DELIVERY TOTAL:",
                            self.active_request[
                                "delivered_count"
                            ]
                        )

            elif self.orphan_state is not None:

                for item_id, amount in (
                    delivered_by_item.items()
                ):

                    self.orphan_state[
                        "delivered_items"
                    ][item_id] = (
                        self.orphan_state[
                            "delivered_items"
                        ].get(item_id, 0) + amount
                    )

            if slot_total(slot) > 0:
                break

    def configure_recipe(self, request_id, recipe_id):

        current_recipe_id, current_output_item = (
            self.machine.get_current_recipe_info()
        )

        if current_recipe_id == recipe_id:
            return True

        print("RECIPE CHANGE REQUEST:")
        print("CURRENT RECIPE:", current_recipe_id)
        print("TARGET RECIPE:", recipe_id)

        result = self.machine.set_recipe(recipe_id)

        print("RECIPE CHANGE RESULT:", result)
        print(
            "RECIPE CHANGE STATUS:",
            result.get("status")
        )
        print(
            "RECIPE AFTER CHANGE:",
            result.get("updated_recipe_id")
        )

        if not result.get("success"):

            print(
                "RECIPE CHANGE FAILED:",
                "TARGET:", recipe_id,
                "RESULT:", result
            )

            self.send_result(
                request_id,
                "failed",
                "Recipe change failed",
                recipe_id,
                {
                    "recipe_change_result": str(
                        result.get("result")
                    ),
                    "recipe_change_status": (
                        result.get("status")
                    ),
                    "recipe_after_change": str(
                        result.get("updated_recipe_id")
                    ),
                }
            )

            return False

        print(
            "RECIPE CHANGE VERIFIED:",
            recipe_id
        )

        return True

    def process_command(self, command):

        action = command.get("action")

        request_id = command.get("request_id")
        recipe_id = command.get("recipe_id")

        if not request_id or not recipe_id:

            print("INVALID COMMAND")
            return

        if action != "produce":

            print("UNKNOWN ACTION:", action)
            return

        command_outpost = command.get(
            "outpost_id",
            self.outpost_id
        )

        if command_outpost != self.outpost_id:

            self.send_result(
                request_id,
                "failed",
                "Outpost mismatch",
                recipe_id
            )

            return

        if (
            self.active_request is not None
            or self.orphan_state is not None
            or self.machine.is_running()
        ):

            self.send_result(
                request_id,
                "busy",
                "Machine is already processing",
                recipe_id
            )

            return

        if (
            self.input_total() > 0
            or not self.all_buffers_empty()
        ):

            self.send_result(
                request_id,
                "busy",
                "Machine buffers are not empty",
                recipe_id
            )

            return

        batches = command.get("count", 1)

        if (
            not isinstance(batches, int)
            or isinstance(batches, bool)
            or batches < 1
        ):

            self.send_result(
                request_id,
                "failed",
                "Invalid production count",
                recipe_id
            )

            return

        recipe = self.machine.get_recipe(recipe_id)

        if recipe is None:

            self.send_result(
                request_id,
                "failed",
                "Recipe not found",
                recipe_id
            )

            return

        if not self.configure_recipe(
            request_id,
            recipe_id
        ):
            return

        print(
            "INPUT LOAD START:",
            self.get_time(),
            "BATCHES:",
            batches
        )

        loaded, message = self.machine.load_inputs(
            recipe,
            batches
        )

        if not loaded:

            print("INPUT LOAD FAILED:", message)

            self.send_result(
                request_id,
                "failed",
                message,
                recipe_id
            )

            return

        print(
            "INPUT LOAD COMPLETE:",
            self.get_time(),
            "INPUT:",
            self.input_total()
        )

        current_time = self.get_time()

        self.active_request = {
            "request_id": request_id,
            "recipe_id": recipe_id,
            "outpost_id": self.outpost_id,

            "output_item": recipe.output_item,
            "batches": batches,
            "expected_count": (
                recipe.output_count * batches
            ),

            "delivered_count": 0,

            "input_loaded_time": current_time,
            "started_time": None,
        }

        print("PRODUCTION START CHECK:", current_time)

        if self.machine.is_running():

            self.active_request["started_time"] = (
                self.get_time()
            )

            print(
                "PRODUCTION STARTED:",
                "DELAY =",
                self.active_request["started_time"]
                - self.active_request["input_loaded_time"]
            )

        self.send_result(
            request_id,
            "accepted",
            "Inputs loaded; production start pending",
            recipe_id
        )

        print(
            "COMMAND ACCEPTED:",
            request_id,
            "BATCHES:",
            batches
        )

    def check_production_start(self):

        if self.active_request is None:
            return

        if self.active_request["started_time"] is not None:
            return

        if self.machine.is_running():

            self.active_request["started_time"] = (
                self.get_time()
            )

            print(
                "PRODUCTION STARTED:",
                "DELAY =",
                self.active_request["started_time"]
                - self.active_request["input_loaded_time"]
            )

    def check_completion(self):

        if self.active_request is None:
            return

        request = self.active_request

        if not self.machine.is_completion_ready():
            return

        if request["started_time"] is None:
            return

        request_id = request["request_id"]
        recipe_id = request["recipe_id"]

        details = {
            "output_item": request["output_item"],
            "expected_output": request["expected_count"],
            "delivered_count": request["delivered_count"],
        }

        if self.has_byproduct_buffer():

            details["byproduct_remaining"] = (
                self._get_byproduct_items()
            )

        else:

            details.update({
                "production_completed": True,
                "delivery_pending": False,
                "pending_output_items": {},
            })

        print("PRODUCTION COMPLETED:", request_id)

        self.send_result(
            request_id,
            "completed",
            "Production and all output delivery completed",
            recipe_id,
            details
        )

        self.active_request = None

        print(
            "ORDER RELEASED:",
            request_id,
            "NEXT ORDER READY"
        )

    def _get_byproduct_items(self):

        for buffer in self.get_buffers():

            if buffer["type"] == "byproduct":
                return slot_item_summary(buffer["slot"])

        return {}

    def receive_commands(self):

        if self.active_request is not None:
            return

        if self.orphan_state is not None:
            return

        if self.machine.is_running():
            return

        if self.input_total() > 0:
            return

        if not self.all_buffers_empty():
            return

        while True:

            received = self.comms.receive(
                self.command_channel
            )

            if received is None:
                break

            if getattr(received, "status", None) == "empty":
                break

            packet = getattr(
                received,
                "packet",
                None
            )

            if packet is None:
                continue

            command = getattr(
                packet,
                "value",
                None
            )

            if not isinstance(command, dict):
                continue

            self.process_command(command)

            if (
                self.active_request is not None
                or self.orphan_state is not None
            ):
                break

    def send_status(self):

        input_state = self.get_input_state()

        status = {
            "machine_id": self.machine_id,
            "outpost_id": self.outpost_id,

            "running": self.machine.is_running(),

            "active_request": (
                self.active_request["request_id"]
                if self.active_request is not None
                else None
            ),

            "orphan_managed": (
                self.orphan_state is not None
            ),

            "orphan_reason": (
                self.orphan_state["reason"]
                if self.orphan_state is not None
                else None
            ),

            "input_count": input_state["count"],
            "input_items": input_state["items"],

            "output_count": self.get_main_output_total(),
            "output_items": self.get_main_output_items(),

            "progress": self.machine.get_progress(),
        }

        if self.orphan_state is not None:

            status["orphan_input_recovery_status"] = (
                self.orphan_state.get(
                    "input_recovery_status"
                )
            )

            status["orphan_input_recovery_message"] = (
                self.orphan_state.get(
                    "input_recovery_message"
                )
            )

            status["orphan_missing_fluids"] = (
                self.orphan_state.get(
                    "missing_fluids",
                    {}
                )
            )

        if self.has_byproduct_buffer():

            status["byproduct_count"] = (
                self.get_byproduct_total()
            )

            status["byproduct_items"] = (
                self._get_byproduct_items()
            )

        if self.active_request is not None:

            status["output_item"] = (
                self.active_request["output_item"]
            )

            status["delivered_count"] = (
                self.active_request["delivered_count"]
            )

            status["expected_count"] = (
                self.active_request["expected_count"]
            )

        if self.orphan_state is not None:

            status["orphan_recipe_id"] = (
                self.orphan_state["recipe_id"]
            )

            status["orphan_output_item"] = (
                self.orphan_state["output_item"]
            )

            status["orphan_delivered_items"] = (
                self.orphan_state["delivered_items"]
            )

        self.send_message(
            self.status_channel,
            status
        )

        print(
            "STATUS:",
            "RUNNING =", status["running"],
            "PROGRESS =", status["progress"],
            "INPUT =", status["input_count"],
            "OUTPUT =", status["output_count"],
            "OUTPUT ITEMS =", status["output_items"],
            "ACTIVE REQUEST =", status["active_request"],
            "ORPHAN MANAGED =", status["orphan_managed"]
        )

    def startup(self):

        print("=== PRODUCTION CONTROLLER v1.2 ===")
        print("MACHINE:", self.machine_id)
        print("OUTPOST:", self.outpost_id)
        print("COMMAND CHANNEL:", self.command_channel)
        print("POLL INTERVAL:", self.poll_interval)
        print(
            "STATUS INTERVAL:",
            self.status_interval,
            "CYCLES"
        )
        print("MODE: RESERVATION-FREE PRODUCTION")
        print("SHARED INPUT LOADER: ENABLED")
        print("SHARED SLOT UTILS: ENABLED")
        print("SHARED COMMUNICATION: ENABLED")
        print("SHARED RECIPE UTILS: ENABLED")
        print("SHARED DELIVERY: ENABLED")
        print("ORPHAN MANAGEMENT: ENABLED")
        print("AUTOMATIC ORPHAN DELIVERY: ENABLED")
        print("FLUID-AWARE ORPHAN RECOVERY: ENABLED")
        print("RECOVERY COMMANDS: DISABLED")
        print(
            "BUSY TRANSFER RETRY:",
            self.busy_retry_cycles,
            "CYCLES"
        )

        self.adopt_orphan_state("startup")

    def run(self):

        self.startup()

        while True:

            self.cycle += 1

            try:

                self.adopt_orphan_state("runtime")

                if not self.machine.is_running():

                    self.deliver_outputs()

                self.check_production_start()

                if not self.machine.is_running():

                    self.recover_orphan_inputs()
                    self.check_completion()
                    self.check_orphan_completion()
                    self.receive_commands()

                if self.cycle % self.status_interval == 0:
                    self.send_status()

                self.sleep_fn(self.poll_interval)

            except Exception as error:

                print(
                    "CONTROLLER ERROR:",
                    str(error)
                )

                self.sleep_fn(1)
