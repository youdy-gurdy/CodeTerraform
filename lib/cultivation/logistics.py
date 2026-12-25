# ==========================================
# CROP AUTOMATOR LOGISTICS v1.2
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
    def get_moved_quantity(result, requested):
        moved = getattr(result, "moved", None)

        if (
            not isinstance(moved, int)
            or isinstance(moved, bool)
            or moved < 0
            or moved > requested
        ):
            return 0

        return moved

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

    def get_terraformer_ids(self, outpost_id):
        network = get_component("outpost_network")

        if network is None:
            self.log("Terraformer discovery failed: Outpost Network not found")
            return []

        try:
            outposts = network.outposts()
        except Exception as error:
            self.log("Terraformer discovery failed: " + str(error))
            return []

        outpost = None

        for reference in outposts:
            if reference.id == outpost_id:
                outpost = reference
                break

        if outpost is None:
            self.log(
                "Terraformer discovery failed: Outpost not found: "
                + str(outpost_id)
            )
            return []

        try:
            terraformers = outpost.buildings("plant_terraformer")
        except Exception as error:
            self.log(
                "Terraformer query failed: "
                + str(outpost_id)
                + " "
                + str(error)
            )
            return []

        result = []

        for terraformer in terraformers:
            if terraformer.id:
                result.append(terraformer.id)

        self.log(
            "Terraformers found: "
            + str(len(result))
            + " at "
            + str(outpost_id)
        )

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

            if (
                not isinstance(moved, int)
                or isinstance(moved, bool)
                or moved <= 0
            ):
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

    def transfer_output_to_terraformers(self, outpost_id):
        remaining = self.get_slot_item_count(
            self.machine.output,
            "forage"
        )

        if remaining <= 0:
            return 0

        terraformer_ids = self.get_terraformer_ids(outpost_id)

        for terraformer_id in terraformer_ids:
            if remaining <= 0:
                break

            terraformer = get_component(terraformer_id)

            if terraformer is None:
                continue

            try:
                requirements = terraformer.batch_requirements() or {}
                input_count = terraformer.input.count()
                input_capacity = terraformer.input.capacity()
                existing_forage = self.get_slot_item_count(
                    terraformer.input,
                    "forage"
                )
            except Exception as error:
                self.log(
                    "Terraformer input read failed: " +
                    terraformer_id + " " + str(error)
                )
                continue

            forage_required = requirements.get("forage", 0)

            if (
                not isinstance(forage_required, (int, float))
                or isinstance(forage_required, bool)
                or forage_required <= 0
            ):
                continue

            available_space = input_capacity - input_count
            remaining_requirement = max(
                0,
                forage_required - existing_forage
            )

            quantity = min(
                remaining,
                available_space,
                remaining_requirement
            )

            if quantity <= 0:
                continue

            try:
                connection = self.machine.output.connect(
                    terraformer_id
                )

                if getattr(connection, "status", None) != "ok":
                    self.log(
                        "Terraformer output connection failed: " +
                        terraformer_id + " status=" +
                        str(getattr(connection, "status", None))
                    )
                    continue

                connected_id = self.machine.output.connected_id()

                if connected_id != terraformer_id:
                    self.log(
                        "Terraformer output connection mismatch: " +
                        terraformer_id
                    )
                    continue

                result = self.machine.output.send(
                    "forage",
                    quantity,
                    None,
                    "exact"
                )

            except Exception as error:
                self.log(
                    "Terraformer output transfer error: " +
                    terraformer_id + " " + str(error)
                )
                continue

            moved = self.get_moved_quantity(result, quantity)

            if moved > 0:
                remaining -= moved

                self.log(
                    "Output transferred: " + str(moved) +
                    " forage to Terraformer " + terraformer_id
                )

            if (
                moved != quantity
                or getattr(result, "status", None) != "ok"
            ):
                self.log(
                    "Terraformer transfer incomplete: " +
                    terraformer_id +
                    " status=" +
                    str(getattr(result, "status", None)) +
                    " moved=" + str(moved) +
                    " requested=" + str(quantity)
                )

        return remaining

    def transfer_output_to_warehouse(self, outpost_id):
        output_count = self.get_slot_item_count(
            self.machine.output,
            "forage"
        )

        if output_count <= 0:
            return True

        snapshot = self.get_storage_snapshot(outpost_id)

        if snapshot is None:
            return False

        remaining = self.transfer_output_to_terraformers(
            outpost_id
        )

        if remaining <= 0:
            return True

        plan = get_destination(
            outpost_id,
            "forage",
            remaining,
            allowed_types=["warehouse"],
            snapshot=snapshot
        )

        destinations = plan.get("destinations", [])

        if not destinations:
            self.log(
                "No Warehouse capacity for output: " + str(remaining)
            )
            return False

        if len(destinations) != 1:
            self.log(
                "Invalid Storage Manager forage destination count: " +
                str(len(destinations))
            )
            return False

        destination = destinations[0]
        destination_id = destination.get("equipment_id")

        if not destination_id:
            self.log("Storage Manager returned an invalid forage destination")
            return False

        selected_equipment = None

        for equipment in snapshot.get("equipment", []):
            if equipment.get("id") == destination_id:
                selected_equipment = equipment
                break

        if selected_equipment is None:
            self.log(
                "Selected forage warehouse missing from snapshot: " +
                str(destination_id)
            )
            return False

        fill_percent = selected_equipment.get("fill_percent")

        if (
            not isinstance(fill_percent, (int, float))
            or isinstance(fill_percent, bool)
        ):
            self.log(
                "Selected forage warehouse fill level unavailable: " +
                str(destination_id)
            )
            return False

        if fill_percent >= 80:
            self.log(
                "Forage warehouse limit reached: " +
                str(destination_id) +
                " fill=" + str(fill_percent) + "%"
            )
            return False

        allocated = min(
            destination.get("quantity", 0),
            remaining
        )

        if allocated <= 0:
            self.log("No forage capacity in selected warehouse")
            return False

        result = execute_transfer(
            self.machine.id,
            destination_id,
            "forage",
            allocated
        )

        moved = result.get("moved", 0)

        if (
            not isinstance(moved, int)
            or isinstance(moved, bool)
            or moved < 0
            or moved > allocated
        ):
            moved = 0

        if moved > 0:
            remaining -= moved

            self.log(
                "Output transferred: " + str(moved) +
                " forage to " + destination_id
            )

        if (
            not result.get("success", False)
            or moved != allocated
        ):
            self.log(
                "Output transfer incomplete: " +
                str(result.get("status")) +
                " moved=" + str(moved) +
                " requested=" + str(allocated)
            )

        if remaining > 0:
            self.log(
                "Output transfer remaining: " + str(remaining)
            )
            return False

        return True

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