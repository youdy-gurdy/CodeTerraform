# ==========================================
# CROP AUTOMATOR CONTROLLER v1.0
# Coordinate crop assignment, treatments, jobs, and logistics
# ==========================================


from cultivation.assignment import get_assigned_sectors
from cultivation.logistics import CropAutomatorLogistics
from cultivation.jobs import CropAutomatorJobs
from cultivation.treatments import CropAutomatorTreatments


class CropAutomatorController:

    def __init__(
        self,
        machine,
        outpost,
        plant_layout,
        crop_config,
        fertilizer_id="fertilizer",
        accelerant_id="growth_accelerant",
        stock_target=50,
        replenish_threshold=20,
        output_transfer_threshold=10000,
        poll_interval=1,
        accelerant_duration_hours=8,
        accelerant_speed_multiplier=2,
        fertilizer_duration_hours=8,
        sleep_fn=None,
        log_fn=print
    ):
        if sleep_fn is None:
            raise ValueError("sleep_fn is required")

        self.machine = machine
        self.outpost = outpost
        self.outpost_id = outpost.id
        self.plant_layout = plant_layout
        self.crop_config = crop_config

        self.fertilizer_id = fertilizer_id
        self.accelerant_id = accelerant_id
        self.stock_target = stock_target
        self.replenish_threshold = replenish_threshold
        self.output_transfer_threshold = output_transfer_threshold
        self.poll_interval = poll_interval
        self.sleep_fn = sleep_fn
        self.log_fn = log_fn

        self.logistics = CropAutomatorLogistics(machine, log_fn)
        self.jobs = CropAutomatorJobs(
            machine, self.logistics, sleep_fn, log_fn
        )
        self.treatments = CropAutomatorTreatments(
            machine=machine,
            jobs=self.jobs,
            logistics=self.logistics,
            fertilizer_id=fertilizer_id,
            accelerant_id=accelerant_id,
            accelerant_duration_hours=accelerant_duration_hours,
            accelerant_speed_multiplier=accelerant_speed_multiplier,
            fertilizer_duration_hours=fertilizer_duration_hours,
            log_fn=log_fn
        )

    def log(self, message):
        self.log_fn("[CROP AUTOMATOR] " + str(message))

    def get_required_material_ids(self, assigned_sectors):
        seed_ids = []

        for sector in assigned_sectors:
            crop_code = self.plant_layout[sector]
            seed_id = self.crop_config[crop_code]["seed_id"]

            if seed_id not in seed_ids:
                seed_ids.append(seed_id)

        result = list(seed_ids)

        if self.fertilizer_id not in result:
            result.append(self.fertilizer_id)
        if self.accelerant_id not in result:
            result.append(self.accelerant_id)

        return result

    def plant_at(self, sector, crop_code):
        crop = self.crop_config[crop_code]
        seed_id = crop["seed_id"]
        cell = self.machine.cell(sector)

        if cell is None or cell.status != "empty" or cell.plant:
            return False

        accelerant_doses, fertilizer_doses = (
            self.treatments.get_treatment_dose_counts(cell, crop)
        )

        if self.logistics.get_slot_item_count(
            self.machine.input, seed_id
        ) < 1:
            self.log("Seed unavailable: " + seed_id)
            return False

        if self.logistics.get_slot_item_count(
            self.machine.input, self.accelerant_id
        ) < accelerant_doses:
            self.log(
                "Growth accelerant unavailable: required=" +
                str(accelerant_doses)
            )
            return False

        if self.logistics.get_slot_item_count(
            self.machine.input, self.fertilizer_id
        ) < fertilizer_doses:
            self.log(
                "Fertilizer unavailable: required=" +
                str(fertilizer_doses)
            )
            return False

        result = self.jobs.submit_and_wait("plant", sector, seed_id)
        if result is None or result.status != "ok":
            return False

        self.log("Planted " + crop["name"] + " at " + sector)

        return self.treatments.apply_growth_treatments(sector, crop)

    def process_sector(self, sector, required_material_ids):
        crop_code = self.plant_layout[sector]
        crop = self.crop_config[crop_code]
        cell = self.machine.cell(sector)

        if cell is None or cell.status == "unknown":
            return

        if cell.plant:
            expected_plant = crop["seed_id"][5:]

            if cell.plant != expected_plant:
                self.log(
                    "Existing crop mismatch; untouched: " + sector +
                    " actual=" + str(cell.plant) +
                    " expected=" + expected_plant
                )
                return

            if cell.status == "growing":
                self.treatments.apply_growth_treatments(sector, crop)
                return

            if cell.status != "mature":
                return

            if not self.logistics.ensure_material_stock(
                self.outpost_id,
                required_material_ids,
                self.stock_target,
                self.replenish_threshold
            ):
                return

            harvested = self.jobs.harvest_at(
                sector,
                crop_code,
                self.crop_config,
                self.outpost_id
            )
            if not harvested:
                return

            cell = self.machine.cell(sector)
            if cell is None:
                return

            if cell.status == "empty" and not cell.plant:
                self.plant_at(sector, crop_code)
            return

        if cell.status != "empty":
            return

        if not self.logistics.ensure_material_stock(
            self.outpost_id,
            required_material_ids,
            self.stock_target,
            self.replenish_threshold
        ):
            return

        self.plant_at(sector, crop_code)

    def run(self):
        assigned_sectors = get_assigned_sectors(
            self.machine,
            self.outpost,
            self.plant_layout,
            self.log_fn
        )

        if not assigned_sectors:
            self.log("No assigned crop cells")
            return

        required_material_ids = self.get_required_material_ids(
            assigned_sectors
        )

        self.log("Outpost: " + str(self.outpost_id))
        self.log("Assigned cells: " + str(len(assigned_sectors)))
        self.log("Required materials: " + str(required_material_ids))

        self.jobs.drain_results()

        while True:
            self.logistics.ensure_material_stock(
                self.outpost_id,
                required_material_ids,
                self.stock_target,
                self.replenish_threshold
            )

            if (
                self.machine.output.count()
                >= self.output_transfer_threshold
            ):
                self.logistics.transfer_output_to_warehouse(
                    self.outpost_id
                )

            for sector in assigned_sectors:
                self.process_sector(sector, required_material_ids)

                if (
                    self.machine.output.count()
                    >= self.output_transfer_threshold
                ):
                    self.logistics.transfer_output_to_warehouse(
                        self.outpost_id
                    )

            self.sleep_fn(self.poll_interval)
