# ==========================================
# SUPPLY DOCK CONTROLLER v1.2
#
# DESIGN:
# - Process Supply Dock assignment and variant-aware transfer commands.
# - Report results through Signal Bus with pending delivery recovery.
# - Reconcile zero-movement transfers against current order state.
# ==========================================

from storage.logistics.transfer import execute_transfer


class SupplyDockController:

    def __init__(
        self,
        dock,
        comms,
        sleep_fn,
        poll_interval=5,
    ):

        if dock is None:
            raise RuntimeError("Supply Dock is unavailable")

        if comms is None:
            raise RuntimeError("Signal Bus is unavailable")

        if not callable(sleep_fn):
            raise RuntimeError("Sleep function is unavailable")

        self.dock = dock
        self.comms = comms
        self.sleep_fn = sleep_fn
        self.poll_interval = poll_interval

        self.dock_id = dock.id

        prefix = "supply_dock_"

        if not isinstance(self.dock_id, str):
            raise RuntimeError("Invalid Supply Dock ID")

        if not self.dock_id.startswith(prefix):
            raise RuntimeError("Unsupported Supply Dock ID")

        dock_number = self.dock_id[len(prefix):]

        if not dock_number.isdigit():
            raise RuntimeError("Invalid Supply Dock ID")

        self.assign_channel = (
            "supply.dock." + dock_number + ".assign"
        )

        self.transfer_channel = (
            "supply.dock." + dock_number + ".transfer"
        )

        self.result_channel = (
            "supply.dock." + dock_number + ".result"
        )

        self.pending_results = []

    @staticmethod
    def get_value(obj, key, default=None):

        if isinstance(obj, dict):
            return obj.get(key, default)

        return getattr(obj, key, default)

    def get_current_order_id(self):

        order = self.dock.current_order()

        if order is None:
            return None

        return self.get_value(order, "id")

    def get_order_remaining(self, order_id, item_id):

        current = self.dock.current_order()

        if current is None:
            return None

        if self.get_value(current, "id") != order_id:
            return None

        required = self.get_value(
            current,
            "requires",
            {}
        ) or {}

        shipped = self.get_value(
            current,
            "shipped",
            {}
        ) or {}

        required_quantity = required.get(item_id, 0)
        shipped_quantity = shipped.get(item_id, 0)
        dock_quantity = self.dock.count(item_id)

        if (
            not isinstance(required_quantity, int)
            or isinstance(required_quantity, bool)
            or not isinstance(shipped_quantity, int)
            or isinstance(shipped_quantity, bool)
            or not isinstance(dock_quantity, int)
            or isinstance(dock_quantity, bool)
        ):
            return None

        return max(
            0,
            required_quantity
            - shipped_quantity
            - dock_quantity
        )

    def print_dock_status(self):

        print("=== DOCK STATUS ===")
        print("DOCK:", self.dock_id)
        print("ORDER:", self.get_current_order_id())
        print("ENABLED:", self.dock.is_enabled())
        print("TOTAL:", self.dock.total())

    def flush_pending_results(self):

        sent_count = 0

        while self.pending_results:

            payload = self.pending_results[0]

            try:

                sent = self.comms.send(
                    self.result_channel,
                    payload
                )

                status = self.get_value(sent, "status")

            except Exception as error:

                print("RESULT RETRY ERROR:", error)
                break

            print("RESULT RETRY:", status)

            if status != "ok":
                break

            self.pending_results.pop(0)
            sent_count += 1

        if self.pending_results:
            print(
                "PENDING RESULTS:",
                len(self.pending_results)
            )

        return sent_count

    def report_result(
        self,
        action,
        order_id,
        status,
        message,
        **kwargs
    ):

        payload = {
            "action": action,
            "order_id": order_id,
            "status": status,
            "message": message,
        }

        payload.update(kwargs)

        self.pending_results.append(payload)

        self.flush_pending_results()

        return True

    def handle_assignment(self, value):

        action = "assign_order"

        if not isinstance(value, dict):

            return self.report_result(
                action,
                None,
                "invalid_request",
                "Assignment payload must be a dictionary"
            )

        order_id = value.get("order_id")

        if value.get("action") != action:

            return self.report_result(
                action,
                order_id,
                "invalid_action",
                "Unsupported assignment action"
            )

        if not isinstance(order_id, str) or not order_id:

            return self.report_result(
                action,
                order_id,
                "invalid_request",
                "Order ID is required"
            )

        current = self.dock.current_order()

        if current is not None:

            current_id = self.get_value(current, "id")

            if current_id != order_id:

                return self.report_result(
                    action,
                    order_id,
                    "busy",
                    "Another order is already assigned",
                    current_order_id=current_id
                )

            if not self.dock.is_enabled():

                if self.dock.total() > 0:

                    return self.report_result(
                        action,
                        order_id,
                        "cargo_present",
                        "Existing order has cargo but dock is disabled"
                    )

                try:

                    result = self.dock.set_enabled(True)

                    if self.get_value(result, "status") != "ok":

                        return self.report_result(
                            action,
                            order_id,
                            "enable_error",
                            self.get_value(
                                result,
                                "message",
                                "Supply Dock enable failed"
                            )
                        )

                except Exception as error:

                    return self.report_result(
                        action,
                        order_id,
                        "enable_error",
                        str(error)
                    )

            if not self.dock.is_enabled():

                return self.report_result(
                    action,
                    order_id,
                    "enable_failed",
                    "Existing order could not be enabled"
                )

            print("EXISTING ORDER REUSED:", order_id)
            self.print_dock_status()

            return self.report_result(
                action,
                order_id,
                "assigned",
                "Existing order reused"
            )

        if self.dock.total() > 0:

            return self.report_result(
                action,
                order_id,
                "cargo_present",
                "Supply Dock contains cargo"
            )

        try:

            result = self.dock.set_order(order_id)

            if self.get_value(result, "status") != "ok":

                return self.report_result(
                    action,
                    order_id,
                    "assignment_failed",
                    self.get_value(
                        result,
                        "message",
                        "Order assignment failed"
                    )
                )

            current = self.dock.current_order()

            if current is None:

                return self.report_result(
                    action,
                    order_id,
                    "assignment_failed",
                    "Order assignment could not be verified"
                )

            if self.get_value(current, "id") != order_id:

                return self.report_result(
                    action,
                    order_id,
                    "assignment_mismatch",
                    "Assigned order does not match request"
                )

            enabled = self.dock.set_enabled(True)

            if self.get_value(enabled, "status") != "ok":

                return self.report_result(
                    action,
                    order_id,
                    "enable_failed",
                    self.get_value(
                        enabled,
                        "message",
                        "Supply Dock enable failed"
                    )
                )

            if not self.dock.is_enabled():

                return self.report_result(
                    action,
                    order_id,
                    "enable_failed",
                    "Supply Dock did not enable"
                )

        except Exception as error:

            return self.report_result(
                action,
                order_id,
                "assignment_error",
                str(error)
            )

        print("ORDER ASSIGNED:", order_id)
        self.print_dock_status()

        return self.report_result(
            action,
            order_id,
            "assigned",
            "Order assigned and shipping enabled"
        )

    def transfer_preflight(
        self,
        order_id,
        source_id,
        item_id,
        quantity,
        properties=None
    ):

        if (
            not isinstance(quantity, int)
            or isinstance(quantity, bool)
            or quantity <= 0
        ):

            return {
                "success": False,
                "status": "invalid_quantity",
                "message": "Quantity must be a positive integer",
            }

        if properties is not None and not isinstance(properties, dict):

            return {
                "success": False,
                "status": "invalid_properties",
                "message": "Properties must be a dictionary or None",
            }

        current = self.dock.current_order()

        if current is None:

            return {
                "success": False,
                "status": "no_active_order",
                "message": "No active order is assigned",
            }

        current_id = self.get_value(current, "id")

        if current_id != order_id:

            return {
                "success": False,
                "status": "order_mismatch",
                "message": "Requested order does not match dock order",
            }

        if not self.dock.is_enabled():

            return {
                "success": False,
                "status": "dock_disabled",
                "message": "Supply Dock is not enabled",
            }

        remaining = self.get_order_remaining(
            order_id,
            item_id
        )

        if remaining is None:

            return {
                "success": False,
                "status": "order_state_unavailable",
                "message": "Could not verify current order quantities",
            }

        if quantity > remaining:

            return {
                "success": False,
                "status": "quantity_exceeded",
                "message": "Quantity exceeds remaining requirement",
                "remaining": remaining,
                "requested": quantity,
            }

        source = get_component(source_id)

        if source is None:

            return {
                "success": False,
                "status": "source_missing",
                "message": "Source equipment is unavailable",
            }

        return {
            "success": True,
            "status": "ready",
            "message": "Order and source preflight completed",
            "remaining": remaining,
        }

    def handle_transfer(self, value):

        action = "deliver"

        if not isinstance(value, dict):

            return self.report_result(
                action,
                None,
                "invalid_request",
                "Transfer payload must be a dictionary"
            )

        order_id = value.get("order_id")
        source_id = value.get("source_id")
        item_id = value.get("item_id")
        properties = value.get("properties")
        quantity = value.get("quantity")

        if value.get("action") != action:

            return self.report_result(
                action,
                order_id,
                "invalid_action",
                "Unsupported transfer action"
            )

        if not all(
            isinstance(entry, str) and entry
            for entry in (order_id, source_id, item_id)
        ):

            return self.report_result(
                action,
                order_id,
                "invalid_request",
                "Order, source and item identifiers are required"
            )

        preflight = self.transfer_preflight(
            order_id,
            source_id,
            item_id,
            quantity,
            properties
        )

        if not preflight.get("success"):

            return self.report_result(
                action,
                order_id,
                preflight["status"],
                preflight["message"],
                source_id=source_id,
                item_id=item_id,
                properties=properties,
                requested=quantity,
                remaining=preflight.get("remaining")
            )

        print("=== GENERIC TRANSFER REQUEST ===")
        print("SOURCE:", source_id)
        print("DESTINATION:", self.dock_id)
        print("ITEM:", item_id)
        print("PROPERTIES:", properties)
        print("QUANTITY:", quantity)

        try:

            result = execute_transfer(
                source_id,
                self.dock_id,
                item_id,
                quantity,
                properties
            )

        except Exception as error:

            return self.report_result(
                action,
                order_id,
                "transfer_error",
                str(error),
                source_id=source_id,
                item_id=item_id,
                properties=properties,
                requested=quantity,
                review_required=True
            )

        print("TRANSFER RESULT:", result)

        if not result.get("success"):

            moved = result.get("moved")

            if (
                isinstance(moved, int)
                and not isinstance(moved, bool)
                and moved == 0
            ):

                remaining = self.get_order_remaining(
                    order_id,
                    item_id
                )

                if remaining == 0:

                    print(
                        "TRANSFER SKIPPED: ORDER ALREADY FULFILLED",
                        "ITEM =", item_id
                    )

                    return self.report_result(
                        action,
                        order_id,
                        "quantity_exceeded",
                        "Order requirement was filled before transfer completed",
                        source_id=source_id,
                        item_id=item_id,
                        properties=properties,
                        requested=quantity,
                        moved=0,
                        remaining=0,
                        review_required=False
                    )

            return self.report_result(
                action,
                order_id,
                result.get("status", "transfer_failed"),
                result.get("message", "Generic transfer failed"),
                source_id=source_id,
                item_id=item_id,
                properties=properties,
                requested=quantity,
                moved=moved,
                source_delta=result.get("source_delta"),
                destination_delta=result.get("destination_delta"),
                review_required=True
            )

        return self.report_result(
            action,
            order_id,
            "accepted",
            "Full transfer verified",
            source_id=source_id,
            item_id=item_id,
            properties=properties,
            requested=quantity,
            moved=result.get("moved"),
            source_delta=result.get("source_delta"),
            destination_delta=result.get("destination_delta"),
            review_required=False
        )

    def process_channel(self, channel, handler):

        processed = 0

        while True:

            try:

                received = self.comms.receive(channel)
                packet = self.get_value(received, "packet")

                if packet is None:
                    break

                value = self.get_value(packet, "value")

                print("MESSAGE CHANNEL:", channel)
                print("MESSAGE:", value)

                try:

                    handler(value)

                except Exception as error:

                    print("HANDLER ERROR:", error)

                    order_id = self.get_value(value, "order_id")

                    if channel == self.assign_channel:
                        action = "assign_order"
                    else:
                        action = "deliver"

                    self.report_result(
                        action,
                        order_id,
                        "handler_error",
                        str(error)
                    )

                processed += 1

            except Exception as error:

                print("RECEIVE ERROR:", channel, error)
                break

        return processed

    def run(self):

        print("=== SUPPLY DOCK CONTROLLER v1.2 ===")
        print("DOCK:", self.dock_id)
        print("MODE: CONTINUOUS")
        print("TRANSFER EXECUTOR: ENABLED")
        print("VARIANT TRANSFER: ENABLED")
        print("PENDING RESULT RETRY: ENABLED")
        print("POLL INTERVAL:", self.poll_interval)

        cycle = 0

        while True:
            cycle += 1

            print("\n=== CONTROLLER CYCLE", cycle, "===")

            self.flush_pending_results()

            assignment_count = self.process_channel(
                self.assign_channel,
                self.handle_assignment
            )

            transfer_count = self.process_channel(
                self.transfer_channel,
                self.handle_transfer
            )

            self.flush_pending_results()

            print("ASSIGNMENTS PROCESSED:", assignment_count)
            print("TRANSFERS PROCESSED:", transfer_count)

            self.sleep_fn(self.poll_interval)
