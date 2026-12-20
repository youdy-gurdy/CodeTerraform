# ==========================================
# DRONE DEPOT
# CONTROLLER v1.3
#
# DESIGN:
# - Receive drone supply and unload requests.
# - Transfer materials from local Warehouses.
# - Manage Depot input/output with one busy state.
# - Grant unload permission only while idle.
# - Release unload lock after completion or departure.
# - Automatically deliver Depot output to Warehouses.
# - Protect supplied materials until the requesting
#   Drone undocks.
# - Allow automatic delivery while other Drones are docked.
# - Recover existing Depot stock on startup without waiting
#   for docked Drones.
# - Preserve automatic delivery failure handling.
# - Keep Signal Bus processing non-blocking.
# ==========================================

from transport.drone.depot.communication import (
    get_channels,
    send_message,
)

from storage.core.query import get_outposts_snapshot

from storage.logistics.transfer import (
    execute_transfer,
    execute_transfer_auto,
)

from storage.logistics.adapters.common import (
    DRONE_STATION_CAPACITIES,
)


DEFAULT_POLL_INTERVAL = 5


class DroneDepotController:

    def __init__(
        self,
        station,
        comms,
        sleep_fn,
        poll_interval=DEFAULT_POLL_INTERVAL,
    ):

        if station is None:
            raise RuntimeError("Drone Station is unavailable")

        if comms is None:
            raise RuntimeError("Signal Bus is unavailable")

        if not callable(sleep_fn):
            raise RuntimeError("Sleep function is unavailable")

        if (
            not isinstance(poll_interval, (int, float))
            or isinstance(poll_interval, bool)
            or poll_interval <= 0
        ):
            raise ValueError("Invalid poll interval")

        self.station = station
        self.comms = comms
        self.sleep_fn = sleep_fn
        self.poll_interval = poll_interval

        self.depot_id = station.id

        outpost = station.outpost

        if callable(outpost):
            outpost = outpost()

        self.outpost_id = getattr(
            outpost,
            "id",
            outpost
        )

        if (
            not isinstance(self.depot_id, str)
            or not self.depot_id
        ):
            raise RuntimeError("Invalid Depot ID")

        if (
            not isinstance(self.outpost_id, str)
            or not self.outpost_id
        ):
            raise RuntimeError("Invalid Depot Outpost ID")

        # Validate the Depot ID and build its request channel.
        self.request_channel = get_channels(
            self.depot_id,
            "depot"
        )["request"]

        self.state = "idle"
        self.active_drone_id = None

        # Materials supplied to each Drone are protected
        # until that Drone leaves the Station.
        #
        # {
        #     "drone_1": {
        #         "fertilizer": 100,
        #         "seed_sunpetal": 50,
        #     }
        # }
        self.supply_reservations = {}

        # Preserve automatic delivery failure suppression.
        self.last_failures = {}

    # ==========================================
    # COMMON
    # ==========================================

    @staticmethod
    def get_value(obj, key, default=None):

        if isinstance(obj, dict):
            return obj.get(key, default)

        return getattr(obj, key, default)

    @staticmethod
    def validate_identifier(value):

        if not isinstance(value, str) or not value:
            return False

        allowed = (
            "abcdefghijklmnopqrstuvwxyz"
            "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
            "0123456789_.:-"
        )

        for character in value:

            if character not in allowed:
                return False

        return True

    @staticmethod
    def validate_quantity(quantity):

        return (
            isinstance(quantity, int)
            and not isinstance(quantity, bool)
            and quantity > 0
        )

    def set_status(self, message, level="info"):

        try:
            self.station.set_status(message, level)
        except Exception:
            pass

    def get_state(self):

        return {
            "state": self.state,
            "active_drone_id": self.active_drone_id,
            "depot_id": self.depot_id,
            "outpost_id": self.outpost_id,
        }

    # ==========================================
    # I/O LOCK
    # ==========================================

    def begin_delivery(self):

        if self.state != "idle":
            return False

        self.state = "delivering"

        return True

    def end_delivery(self):

        if self.state != "delivering":
            return False

        self.state = "idle"

        return True

    def release_unload(self):

        if self.state != "unloading":
            return False

        self.state = "idle"
        self.active_drone_id = None

        print(
            "DEPOT UNLOAD LOCK RELEASED:",
            self.depot_id
        )

        return True

    # ==========================================
    # SIGNAL BUS
    # ==========================================

    def send_response(
        self,
        drone_id,
        response_type,
        **kwargs
    ):

        try:

            channels = get_channels(
                self.depot_id,
                drone_id
            )

        except Exception as error:

            print(
                "DEPOT RESPONSE CHANNEL ERROR:",
                str(error)
            )

            return False

        payload = {
            "type": response_type,
            "depot_id": self.depot_id,
            "drone_id": drone_id,
        }

        payload.update(kwargs)

        result = send_message(
            self.comms,
            channels["result"],
            payload
        )

        if not result.get("success"):

            print(
                "DEPOT RESPONSE FAILED:",
                response_type,
                result.get("status")
            )

            return False

        return True

    def receive_request(self):

        received = self.comms.receive(
            self.request_channel
        )

        if received is None:
            return None

        status = self.get_value(
            received,
            "status"
        )

        if status == "empty":
            return None

        packet = self.get_value(
            received,
            "packet"
        )

        if packet is None:
            return None

        value = self.get_value(
            packet,
            "value"
        )

        if not isinstance(value, dict):
            return None

        return value

    def validate_request(self, message):

        if not isinstance(message, dict):
            return False

        drone_id = message.get("drone_id")

        if not self.validate_identifier(drone_id):
            return False

        if message.get("depot_id") != self.depot_id:
            return False

        try:

            channels = get_channels(
                self.depot_id,
                drone_id
            )

        except Exception:
            return False

        if message.get("reply_channel") != channels["result"]:
            return False

        return True

    # ==========================================
    # DEPOT STOCK
    # ==========================================

    def get_stock_snapshot(self):

        try:

            snapshot = get_outposts_snapshot([
                self.outpost_id
            ])

        except Exception as error:

            return None, {
                "status": "inventory_scan_error",
                "message": str(error),
            }

        if not snapshot.get("success"):

            return None, {
                "status": "inventory_scan_failed",
                "message": "Storage Manager scan failed",
            }

        if self.outpost_id not in snapshot.get(
            "scanned_outposts",
            []
        ):

            return None, {
                "status": "outpost_not_scanned",
                "message": "Depot outpost was not scanned",
            }

        if snapshot.get("errors"):

            return None, {
                "status": "inventory_scan_error",
                "message": "Storage Manager reported scan errors",
            }

        return snapshot, None

    def get_warehouses(self, snapshot):

        warehouses = []

        for equipment in snapshot.get("equipment", []):

            if equipment.get("outpost_id") != self.outpost_id:
                continue

            if equipment.get("type") != "warehouse":
                continue

            if not equipment.get("powered"):
                continue

            equipment_id = equipment.get("id")

            if not isinstance(equipment_id, str):
                continue

            warehouses.append(equipment)

        return warehouses

    @staticmethod
    def get_warehouse_item_count(
        warehouse,
        item_id
    ):

        total = 0

        for stack in warehouse.get("stacks", []):

            if (
                stack.get("item_id") == item_id
                and stack.get("properties") is None
            ):

                count = stack.get("count", 0)

                if (
                    isinstance(count, int)
                    and not isinstance(count, bool)
                    and count > 0
                ):
                    total += count

        return total

    # ==========================================
    # DEPOT CAPACITY
    # ==========================================

    def get_available_capacity(self, item_id):

        station_type = getattr(
            self.station,
            "type_id",
            None
        )

        capacity = DRONE_STATION_CAPACITIES.get(
            station_type
        )

        if capacity is None:
            return 0, "unsupported_depot_type"

        try:

            stacks = self.station.output.stacks()

            current_total = 0
            item_exists = False

            for stack in stacks:

                if stack.count <= 0:
                    continue

                current_total += stack.count

                if (
                    stack.id == item_id
                    and stack.properties is None
                ):
                    item_exists = True

            available = max(
                0,
                capacity - current_total
            )

            if (
                not item_exists
                and self.station.slots_used()
                >= self.station.slot_capacity()
            ):

                return 0, "destination_slots_full"

            return available, "ok"

        except Exception as error:

            print(
                "DEPOT CAPACITY ERROR:",
                str(error)
            )

            return 0, "destination_read_error"

    # ==========================================
    # SUPPLY RESERVATIONS
    # ==========================================

    def reserve_supply(
        self,
        drone_id,
        item_id,
        quantity
    ):

        if (
            not isinstance(quantity, int)
            or isinstance(quantity, bool)
            or quantity <= 0
        ):
            return

        reservations = self.supply_reservations.get(
            drone_id
        )

        if reservations is None:

            reservations = {}

            self.supply_reservations[drone_id] = reservations

        reservations[item_id] = (
            reservations.get(item_id, 0)
            + quantity
        )

        print(
            "DEPOT SUPPLY RESERVED:",
            drone_id,
            item_id,
            quantity
        )

    def get_reserved_quantity(self, item_id):

        total = 0

        for reservations in self.supply_reservations.values():

            quantity = reservations.get(
                item_id,
                0
            )

            if (
                isinstance(quantity, int)
                and not isinstance(quantity, bool)
                and quantity > 0
            ):
                total += quantity

        return total

    def update_supply_reservations(self):

        try:

            docked = self.station.get_docked()

        except Exception as error:

            print(
                "DEPOT RESERVATION DOCK CHECK ERROR:",
                str(error)
            )

            return None

        if docked is None:
            return None

        docked_ids = set(docked)

        released = []

        for drone_id in list(self.supply_reservations.keys()):

            if drone_id in docked_ids:
                continue

            released.append(drone_id)

            del self.supply_reservations[drone_id]

        for drone_id in released:

            print(
                "DEPOT SUPPLY RESERVATION RELEASED:",
                drone_id
            )

        return docked_ids

    # ==========================================
    # SUPPLY
    # ==========================================

    def execute_supply(
        self,
        item_id,
        quantity
    ):

        snapshot, error = self.get_stock_snapshot()

        if error:

            return {
                "status": error["status"],
                "message": error["message"],
                "moved": 0,
            }

        warehouses = self.get_warehouses(snapshot)

        if not warehouses:

            return {
                "status": "warehouse_missing",
                "message": "No Warehouse found in Depot outpost",
                "moved": 0,
            }

        source_total = 0

        for warehouse in warehouses:

            source_total += self.get_warehouse_item_count(
                warehouse,
                item_id
            )

        if source_total <= 0:

            return {
                "status": "insufficient_stock",
                "message": "Requested material is unavailable",
                "moved": 0,
            }

        available_capacity, capacity_status = (
            self.get_available_capacity(item_id)
        )

        if capacity_status != "ok":

            return {
                "status": capacity_status,
                "message": "Depot capacity is unavailable",
                "moved": 0,
            }

        if available_capacity <= 0:

            return {
                "status": "destination_full",
                "message": "Depot has no available capacity",
                "moved": 0,
            }

        target_quantity = min(
            quantity,
            source_total,
            available_capacity
        )

        remaining = target_quantity
        moved_total = 0
        last_failure = None

        for warehouse in warehouses:

            if remaining <= 0:
                break

            available = self.get_warehouse_item_count(
                warehouse,
                item_id
            )

            if available <= 0:
                continue

            transfer_quantity = min(
                remaining,
                available
            )

            result = execute_transfer(
                source_id=warehouse["id"],
                destination_id=self.depot_id,
                item_id=item_id,
                quantity=transfer_quantity,
                properties=None
            )

            moved = result.get("moved", 0)

            if (
                isinstance(moved, int)
                and not isinstance(moved, bool)
                and moved > 0
            ):

                moved_total += moved
                remaining -= moved

            if not result.get("success"):

                last_failure = result.get(
                    "status",
                    "transfer_failed"
                )

                # Do not continue after an unverified partial transfer.
                if moved > 0:
                    break

                if last_failure in (
                    "insufficient_stock",
                    "source_read_error",
                    "source_missing",
                ):
                    continue

                break

        if moved_total >= quantity:

            return {
                "status": "completed",
                "message": "Supply completed",
                "moved": moved_total,
            }

        if moved_total > 0:

            return {
                "status": "partial",
                "message": "Supply partially completed",
                "moved": moved_total,
            }

        if source_total < quantity:

            return {
                "status": "insufficient_stock",
                "message": "Warehouse stock is insufficient",
                "moved": 0,
            }

        if available_capacity < quantity:

            return {
                "status": "destination_capacity_insufficient",
                "message": "Depot capacity is insufficient",
                "moved": 0,
            }

        return {
            "status": last_failure or "transfer_failed",
            "message": "Warehouse to Depot transfer failed",
            "moved": 0,
        }

    def handle_supply_request(self, message):

        drone_id = message.get("drone_id")
        item_id = message.get("item_id")
        quantity = message.get("quantity")

        if not self.validate_identifier(item_id):

            self.send_response(
                drone_id,
                "supply_result",
                item_id=item_id,
                requested=quantity,
                moved=0,
                status="invalid_item",
                message="Invalid item ID"
            )

            return

        if not self.validate_quantity(quantity):

            self.send_response(
                drone_id,
                "supply_result",
                item_id=item_id,
                requested=quantity,
                moved=0,
                status="invalid_quantity",
                message="Quantity must be a positive integer"
            )

            return

        if self.state != "idle":

            self.send_response(
                drone_id,
                "supply_result",
                item_id=item_id,
                requested=quantity,
                moved=0,
                status="busy",
                message="Depot is busy"
            )

            return

        self.state = "supplying"

        try:

            result = self.execute_supply(
                item_id,
                quantity
            )

            moved = result.get("moved", 0)

            # Protect supplied materials before returning to idle.
            if (
                isinstance(moved, int)
                and not isinstance(moved, bool)
                and moved > 0
            ):

                self.reserve_supply(
                    drone_id,
                    item_id,
                    moved
                )

        except Exception as error:

            result = {
                "status": "supply_error",
                "message": str(error),
                "moved": 0,
            }

        finally:

            self.state = "idle"

        self.send_response(
            drone_id,
            "supply_result",
            item_id=item_id,
            requested=quantity,
            moved=result.get("moved", 0),
            status=result.get("status", "failed"),
            message=result.get("message", "")
        )

        print(
            "DEPOT SUPPLY:",
            drone_id,
            item_id,
            result.get("moved", 0),
            result.get("status")
        )

    # ==========================================
    # UNLOAD
    # ==========================================

    def is_drone_docked(self, drone_id):

        try:

            docked = self.station.get_docked()

            return drone_id in docked

        except Exception as error:

            print(
                "DEPOT DOCK STATUS ERROR:",
                str(error)
            )

            # Unknown is not treated as confirmed departure.
            return None

    def handle_unload_request(self, message):

        drone_id = message.get("drone_id")

        if self.state != "idle":

            self.send_response(
                drone_id,
                "unload_permission",
                status="denied",
                message="Depot is busy"
            )

            return

        if self.is_drone_docked(drone_id) is not True:

            self.send_response(
                drone_id,
                "unload_permission",
                status="denied",
                message="Drone docking state could not be verified"
            )

            return

        self.state = "unloading"
        self.active_drone_id = drone_id

        sent = self.send_response(
            drone_id,
            "unload_permission",
            status="granted",
            message="Unload permission granted"
        )

        if not sent:
            self.release_unload()
            return

        print(
            "DEPOT UNLOAD GRANTED:",
            drone_id
        )

    def receive_unload_completion(self):

        try:

            pending = self.comms.pending(
                self.request_channel
            ) or []

        except Exception as error:

            print(
                "DEPOT PENDING ERROR:",
                str(error)
            )

            return False

        for packet in pending:

            value = self.get_value(
                packet,
                "value"
            )

            if not isinstance(value, dict):
                continue

            if value.get("type") != "unload_complete":
                continue

            if value.get("drone_id") != self.active_drone_id:
                continue

            if value.get("depot_id") != self.depot_id:
                continue

            try:

                channels = get_channels(
                    self.depot_id,
                    self.active_drone_id
                )

            except Exception:
                continue

            if value.get("reply_channel") != channels["result"]:
                continue

            message_id = self.get_value(
                packet,
                "id"
            )

            if message_id is None:
                continue

            try:

                received = self.comms.receive(
                    self.request_channel,
                    message_id
                )

            except Exception as error:

                print(
                    "DEPOT UNLOAD RECEIVE ERROR:",
                    str(error)
                )

                return False

            received_packet = self.get_value(
                received,
                "packet"
            )

            if received_packet is None:
                return False

            completion = self.get_value(
                received_packet,
                "value"
            )

            if not isinstance(completion, dict):
                return False

            if completion.get("type") != "unload_complete":
                return False

            if completion.get("drone_id") != self.active_drone_id:
                return False

            if completion.get("depot_id") != self.depot_id:
                return False

            print(
                "DEPOT UNLOAD COMPLETE:",
                self.active_drone_id,
                completion.get("status")
            )

            self.release_unload()

            return True

        return False

    def process_unload_state(self):

        if self.state != "unloading":
            return

        if self.receive_unload_completion():
            return

        docked = self.is_drone_docked(
            self.active_drone_id
        )

        if docked is False:

            print(
                "DEPOT UNLOAD ABORTED:",
                self.active_drone_id
            )

            self.release_unload()

    # ==========================================
    # AUTOMATIC STORAGE DELIVERY
    # ==========================================

    def deliver_stack(
        self,
        stack,
        quantity=None
    ):

        item_id = self.get_value(
            stack,
            "id"
        )

        stack_quantity = self.get_value(
            stack,
            "count",
            0
        )

        properties = self.get_value(
            stack,
            "properties"
        )

        if not isinstance(item_id, str) or not item_id:
            return None

        if (
            not isinstance(stack_quantity, int)
            or isinstance(stack_quantity, bool)
            or stack_quantity <= 0
        ):
            return None

        if properties is not None:
            return None

        if quantity is None:
            quantity = stack_quantity

        if (
            not isinstance(quantity, int)
            or isinstance(quantity, bool)
            or quantity <= 0
        ):
            return None

        quantity = min(
            quantity,
            stack_quantity
        )

        return execute_transfer_auto(
            source_id=self.depot_id,
            item_id=item_id,
            quantity=quantity,
            properties=None
        )

    def process_auto_delivery(self):

        if self.state != "idle":
            return

        docked_ids = self.update_supply_reservations()

        if docked_ids is None:
            return

        try:

            stacks = self.station.output.stacks()

        except Exception as error:

            self.set_status(
                "Failed to read Depot stock",
                "error"
            )

            print(
                "DRONE STATION STOCK ERROR:",
                str(error)
            )

            return

        for stack in stacks:

            if self.state != "idle":
                break

            item_id = self.get_value(
                stack,
                "id"
            )

            quantity = self.get_value(
                stack,
                "count",
                0
            )

            properties = self.get_value(
                stack,
                "properties"
            )

            if not isinstance(item_id, str) or not item_id:
                continue

            if (
                not isinstance(quantity, int)
                or isinstance(quantity, bool)
                or quantity <= 0
            ):
                continue

            if properties is not None:
                continue

            # Do not return materials reserved for docked Drones.
            reserved = self.get_reserved_quantity(
                item_id
            )

            deliverable = max(
                0,
                quantity - reserved
            )

            if deliverable <= 0:
                continue

            if not self.begin_delivery():
                break

            try:

                result = self.deliver_stack(
                    stack,
                    deliverable
                )

                if result is None:
                    continue

                success = result.get("success", False)
                moved = result.get("moved", 0) or 0

                if success and moved > 0:

                    self.last_failures.pop(
                        item_id,
                        None
                    )

                    print(
                        "DRONE STATION DELIVERY:",
                        item_id,
                        "MOVED:",
                        moved,
                        "DESTINATION:",
                        result.get("destination_id")
                    )

                    self.set_status(
                        "Delivered {} units of {}".format(
                            moved,
                            item_id
                        )
                    )

                else:

                    failure_status = result.get(
                        "status",
                        "transfer_failed"
                    )

                    failure_message = result.get(
                        "message",
                        ""
                    )

                    failure_key = (
                        failure_status,
                        failure_message
                    )

                    if self.last_failures.get(item_id) != failure_key:

                        print(
                            "DRONE STATION DELIVERY FAILED:",
                            item_id,
                            "STATUS:",
                            failure_status,
                            "MESSAGE:",
                            failure_message
                        )

                        self.last_failures[item_id] = failure_key

                    self.set_status(
                        "Delivery pending: {}".format(item_id),
                        "warn"
                    )

            except Exception as error:

                failure_key = (
                    "exception",
                    str(error)
                )

                if self.last_failures.get(item_id) != failure_key:

                    print(
                        "DRONE STATION DELIVERY ERROR:",
                        item_id,
                        str(error)
                    )

                    self.last_failures[item_id] = failure_key

                self.set_status(
                    "Delivery error: {}".format(item_id),
                    "warn"
                )

            finally:

                self.end_delivery()

    # ==========================================
    # REQUEST HANDLING
    # ==========================================

    def handle_request(self, message):

        if not self.validate_request(message):

            print(
                "DEPOT INVALID REQUEST:",
                message
            )

            return

        request_type = message.get("type")

        if request_type == "supply_request":

            self.handle_supply_request(message)

        elif request_type == "unload_request":

            self.handle_unload_request(message)

        elif request_type == "unload_complete":

            # Completion is consumed selectively by pending().
            return

        else:

            print(
                "DEPOT UNKNOWN REQUEST:",
                request_type
            )

    # ==========================================
    # MAIN CYCLE
    # ==========================================

    def process_cycle(self):

        if self.state == "unloading":

            self.process_unload_state()

            return

        if self.state != "idle":
            return

        message = self.receive_request()

        if message is None:
            return

        self.handle_request(message)

    def run(self):

        print(
            "=== DRONE DEPOT CONTROLLER v1.3 ==="
        )

        print("DEPOT:", self.depot_id)
        print("OUTPOST:", self.outpost_id)
        print("MODE: CONTINUOUS")
        print("SIGNAL BUS: ENABLED")
        print("SUPPLY REQUESTS: ENABLED")
        print("UNLOAD PERMISSION: ENABLED")
        print("AUTOMATIC STORAGE DELIVERY: ENABLED")
        print("SUPPLY RESERVATIONS: ENABLED")
        print("AUTO DELIVERY WHILE DOCKED: ENABLED")
        print("STARTUP RECOVERY: IMMEDIATE")
        print("POLL INTERVAL:", self.poll_interval)

        self.set_status(
            "Depot controller started"
        )

        while True:

            try:

                self.process_cycle()

                if self.state == "idle":
                    self.process_auto_delivery()

            except Exception as error:

                print(
                    "DRONE DEPOT CYCLE ERROR:",
                    str(error)
                )

                self.set_status(
                    "Drone Depot cycle error",
                    "error"
                )

            self.sleep_fn(
                self.poll_interval
            )
