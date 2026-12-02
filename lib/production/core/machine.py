# ==========================================
# PRODUCTION
# MACHINE ADAPTER v1.2
#
# DESIGN:
# - Provide a unified interface for production machines.
# - Abstract machine-specific access.
# - Automatically connect local water supply for water recipes.
# ==========================================

from production.logistics.input_loader import load_recipe_inputs

from production.utils.slot import (
    slot_total,
    slot_item_summary,
)

from production.utils.recipe import get_current_recipe_info


class BaseMachineAdapter:

    def __init__(self, machine):
        self.machine = machine

    def machine_id(self):
        return self.machine.id

    def outpost_id(self):
        raise NotImplementedError

    def is_running(self):
        return self.machine.is_running()

    def get_progress(self):
        return self.machine.get_progress()

    def get_recipe(self, recipe_id):
        return self.machine.find_recipe(recipe_id)

    def get_current_recipe_info(self):
        return get_current_recipe_info(self.machine)

    def set_recipe(self, recipe_id):

        current_recipe = self.machine.get_recipe()
        current_recipe_id = getattr(
            current_recipe,
            "id",
            current_recipe
        )

        if current_recipe_id == recipe_id:
            return {
                "success": True,
                "unchanged": True,
                "status": "ok",
                "result": None,
                "updated_recipe_id": current_recipe_id,
            }

        try:
            result = self.machine.set_recipe(recipe_id)
        except Exception as error:
            return {
                "success": False,
                "unchanged": False,
                "status": "error",
                "message": str(error),
                "result": None,
                "updated_recipe_id": None,
            }

        try:
            updated_recipe = self.machine.get_recipe()
            updated_recipe_id = getattr(
                updated_recipe,
                "id",
                updated_recipe
            )
        except Exception:
            updated_recipe_id = None

        status = getattr(result, "status", None)

        success = (
            status == "ok"
            and updated_recipe_id == recipe_id
        )

        return {
            "success": success,
            "unchanged": False,
            "status": status,
            "result": result,
            "updated_recipe_id": updated_recipe_id,
        }

    def get_input_state(self):
        raise NotImplementedError

    def recover_stale_inputs(self):

        input_state = self.get_input_state()
        input_items = input_state.get("items", {})

        if not isinstance(input_items, dict):
            return {
                "status": "blocked",
                "message": "Invalid input inventory state",
            }

        try:
            recipe_inputs = self.machine.get_recipe_inputs()
        except Exception:
            recipe_inputs = None

        can_resume = (
            isinstance(recipe_inputs, dict)
            and bool(recipe_inputs)
        )

        if can_resume:

            has_requirement = False

            for item_id, required in recipe_inputs.items():

                if (
                    isinstance(required, bool)
                    or not isinstance(required, int)
                    or required < 0
                ):
                    can_resume = False
                    break

                if required == 0:
                    continue

                has_requirement = True
                available = input_items.get(item_id, 0)

                if (
                    isinstance(available, bool)
                    or not isinstance(available, int)
                    or available < required
                ):
                    can_resume = False
                    break

            if not has_requirement:
                can_resume = False

        if can_resume:
            return {
                "status": "retained",
                "message": "Enough solid inputs remain for one craft",
            }

        try:
            self.machine.input.flush()
        except Exception as error:
            return {
                "status": "blocked",
                "message": "Input flush failed: " + str(error),
            }

        verified_state = self.get_input_state()
        verified_items = verified_state.get("items", {})
        verified_count = verified_state.get("count")

        if verified_count == 0 and verified_items == {}:
            return {
                "status": "cleared",
                "message": "Solid input buffer cleared and verified",
            }

        return {
            "status": "blocked",
            "message": "Input buffer is not empty after flush",
        }

    def load_inputs(self, recipe, batches):
        raise NotImplementedError

    def get_output_buffers(self):
        raise NotImplementedError

    def is_completion_ready(self):

        if self.is_running():
            return False

        if self.get_input_state()["count"] > 0:
            return False

        for buffer in self.get_output_buffers():
            if slot_total(buffer["slot"]) > 0:
                return False

        if self.get_progress() != 0:
            return False

        return True

    def get_status(self):

        input_state = self.get_input_state()
        output_buffers = self.get_output_buffers()

        status = {
            "machine_id": self.machine_id(),
            "outpost_id": self.outpost_id(),
            "running": self.is_running(),
            "input_count": input_state["count"],
            "input_items": input_state["items"],
            "progress": self.get_progress(),
        }

        for buffer in output_buffers:
            buffer_type = buffer["type"]
            slot = buffer["slot"]

            status[buffer_type + "_count"] = slot_total(buffer["slot"])
            status[buffer_type + "_items"] = slot_item_summary(buffer["slot"])

        return status


class FabricatorAdapter(BaseMachineAdapter):

    def outpost_id(self):
        return self.machine.outpost.id

    def ensure_water_connection(self, recipe):

        fluid_inputs = getattr(
            recipe,
            "fluid_inputs",
            {}
        ) or {}

        if fluid_inputs.get("water_in", 0) <= 0:
            return True, "Water supply not required"

        outpost = self.machine.outpost
        water_tank_ids = []

        for ref in outpost.buildings("liquid_tank"):
            tank = get_component(ref.id)

            if tank.fluid() == "water":
                water_tank_ids.append(ref.id)

        connected_id = self.machine.water_in.connected_id()

        if connected_id in water_tank_ids:
            return True, "Water source already connected"

        if not water_tank_ids:
            return False, "No water tank found in outpost"

        target_id = water_tank_ids[0]

        result = self.machine.water_in.connect(target_id)

        if getattr(result, "status", None) != "ok":
            return False, "Water connection failed: " + str(
                getattr(result, "message", result)
            )

        if self.machine.water_in.connected_id() != target_id:
            return False, "Water connection verification failed"

        return True, "Water connected: " + target_id

    def get_input_state(self):

        items = self.machine.get_stockpile() or {}

        return {
            "count": self.machine.get_stockpile_used(),
            "capacity": self.machine.get_stockpile_capacity(),
            "items": items,
        }

    def load_inputs(self, recipe, batches):

        success, message = self.ensure_water_connection(recipe)

        if not success:
            return False, message

        input_state = self.get_input_state()

        return load_recipe_inputs(
            self.machine_id(),
            self.outpost_id(),
            recipe.inputs,
            batches,
            input_state["items"],
            input_state["count"],
            input_state["capacity"],
        )

    def get_output_buffers(self):

        return [
            {
                "type": "main",
                "slot": self.machine.output,
            },
            {
                "type": "byproduct",
                "slot": self.machine.byproduct,
            },
        ]


class SmelterAdapter(BaseMachineAdapter):

    def outpost_id(self):
        return self.machine.outpost.id

    def get_input_state(self):

        return {
            "count": self.machine.get_input_count(),
            "capacity": self.machine.input.capacity(),
            "items": slot_item_summary(self.machine.input),
        }

    def load_inputs(self, recipe, batches):

        input_state = self.get_input_state()

        return load_recipe_inputs(
            self.machine_id(),
            self.outpost_id(),
            recipe.inputs,
            batches,
            input_state["items"],
            input_state["count"],
            input_state["capacity"],
        )

    def get_output_buffers(self):

        return [
            {
                "type": "main",
                "slot": self.machine.output,
            },
        ]
