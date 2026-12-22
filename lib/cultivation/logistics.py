# ==========================================
# CROP AUTOMATOR LOGISTICS v1.0
# Manage input materials and output transfers
# ==========================================


from storage.core.query import get_outposts_snapshot
from storage.core.destinations import get_destination
from storage.logistics.transfer import execute_transfer


class CropAutomatorLogistics:

    def __init__(self, machine, log_fn=print):
        self.machine = machine
        self.log_fn = log_fn

    def log(self, message):
        self.log_fn("[CROP AUTOMATOR] " + str(message))

    @staticmethod
    def get_slot_item_count(slot, item_id):
        total = 0

        for stack in slot.stacks():
            if stack.id == item_id and stack.properties is None:
                total += stack.count

        return total

    @staticmethod
    def get_warehouse_item_count(equipment, item_id):
        total = 0

        for stack in equipment.get("stacks", []):
            if (
                stack.get("item_id") == item_id
                and stack.get("properties") is None
            ):
                total += stack.get("count", 0)

        return total

    def get_storage_snapshot(self, outpost_id):
        try:
            snapshot = get_outposts_snapshot([outpost_id])
        except Exception as error:
            self.log("Storage snapshot failed: " + str(error))
            return None

        if not snapshot.get("success", False):
            self.log("Storage snapshot unsuccessful")
            return None

        if snapshot.get("errors"):
            self.log("Storage snapshot errors: " + str(snapshot.get("errors")))
            return None

        return snapshot

    @staticmethod
    def get_warehouses(snapshot, outpost_id):
        result = []

        for equipment in snapshot.get("equipment", []):
            if equipment.get("outpost_id") != outpost_id:
                continue
            if equipment.get("type") != "warehouse":
                continue

            result.append({
                "id": equipment["id"],
                "stacks": equipment.get("stacks", []),
            })

        return result

    def transfer_material_from_warehouses(
        self, warehouses, item_id, quantity
    ):
        remaining = quantity

        for warehouse in warehouses:
            if remaining <= 0:
                break

            available = self.get_warehouse_item_count(warehouse, item_id)
            if available <= 0:
                continue

            amount = min(available, remaining)
            result = execute_transfer(
                warehouse["id"],
                self.machine.id,
                item_id,
                amount
            )

            if not result.get("success", False):
                self.log(
                    "Material transfer failed: " + item_id +
                    " from " + warehouse["id"] +
                    " status=" + str(result.get("status"))
                )
                break

            moved = result.get("moved", 0)
            if moved <= 0:
                break

            remaining -= moved
            self.log(
                "Material replenished: " + item_id +
                " moved=" + str(moved)
            )

        return remaining == 0

    def ensure_material_stock(
        self,
        outpost_id,
        required_material_ids,
        stock_target,
        replenish_threshold,
        optional_material_ids=None
    ):
        if optional_material_ids is None:
            optional_material_ids = []

        needs_refill = []
        required_refills = []

        for item_id in required_material_ids:
            current = self.get_slot_item_count(self.machine.input, item_id)

            if current <= replenish_threshold:
                needs_refill.append(item_id)
                required_refills.append(item_id)

        for item_id in optional_material_ids:
            if item_id in required_material_ids:
                continue

            current = self.get_slot_item_count(self.machine.input, item_id)

            if current <= replenish_threshold:
                needs_refill.append(item_id)

        if not needs_refill:
            return True

        snapshot = self.get_storage_snapshot(outpost_id)

        if snapshot is None:
            return not required_refills

        warehouses = self.get_warehouses(snapshot, outpost_id)

        if not warehouses:
            self.log("No Warehouse found in outpost")
            return not required_refills

        all_required_success = True

        for item_id in needs_refill:
            current = self.get_slot_item_count(self.machine.input, item_id)

            if current > replenish_threshold:
                continue

            required = stock_target - current

            if required <= 0:
                continue

            success = self.transfer_material_from_warehouses(
                warehouses, item_id, required
            )

            if not success:
                if item_id in required_material_ids:
                    all_required_success = False
                    self.log(
                        "Required material unavailable: " + item_id
                    )
                else:
                    self.log(
                        "Optional material unavailable: " + item_id
                    )
                continue

            actual = self.get_slot_item_count(self.machine.input, item_id)

            if actual < stock_target:
                self.log(
                    "Replenishment incomplete: " + item_id +
                    " current=" + str(actual) +
                    " target=" + str(stock_target)
                )

                if item_id in required_material_ids:
                    all_required_success = False

        return all_required_success

    def transfer_output_to_warehouse(self, outpost_id):
        output_count = self.machine.output.count()

        if output_count <= 0:
            return True

        snapshot = self.get_storage_snapshot(outpost_id)
        if snapshot is None:
            return False

        plan = get_destination(
            outpost_id,
            "forage",
            output_count,
            allowed_types=["warehouse"],
            snapshot=snapshot
        )

        destinations = plan.get("destinations", [])
        if not destinations:
            self.log(
                "No Warehouse capacity for output: " + str(output_count)
            )
            return False

        destination = destinations[0]
        destination_id = destination["equipment_id"]
        allocated = destination["quantity"]

        if allocated <= 0:
            return False

        before = self.machine.output.count()
        result = execute_transfer(
            self.machine.id,
            destination_id,
            "forage",
            allocated
        )
        after = self.machine.output.count()

        if after < before:
            self.log(
                "Output transferred: " + str(before - after) +
                " forage to " + destination_id
            )
            return True

        self.log(
            "Output transfer failed: " + str(result.get("status"))
        )
        return False

    def ensure_output_space(self, required_space, outpost_id):
        capacity = self.machine.output.capacity()
        current = self.machine.output.count()
        available = capacity - current

        if available >= required_space:
            return True

        self.log(
            "Output space insufficient. Required=" +
            str(required_space) + " Available=" + str(available)
        )

        self.transfer_output_to_warehouse(outpost_id)

        capacity = self.machine.output.capacity()
        current = self.machine.output.count()
        available = capacity - current

        return available >= required_space
