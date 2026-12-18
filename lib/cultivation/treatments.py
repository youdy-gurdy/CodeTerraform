# ==========================================
# CROP AUTOMATOR TREATMENTS v1.0
# Manage fertilizer and growth-accelerant coverage
# ==========================================


class CropAutomatorTreatments:

    def __init__(
        self,
        machine,
        jobs,
        logistics,
        fertilizer_id,
        accelerant_id,
        accelerant_duration_hours=8,
        accelerant_speed_multiplier=2,
        fertilizer_duration_hours=8,
        log_fn=print
    ):
        self.machine = machine
        self.jobs = jobs
        self.logistics = logistics
        self.fertilizer_id = fertilizer_id
        self.accelerant_id = accelerant_id
        self.accelerant_duration_hours = accelerant_duration_hours
        self.accelerant_speed_multiplier = accelerant_speed_multiplier
        self.fertilizer_duration_hours = fertilizer_duration_hours
        self.log_fn = log_fn

    def log(self, message):
        self.log_fn("[CROP AUTOMATOR] " + str(message))

    @staticmethod
    def get_required_dose_count(
        required_effect_hours,
        remaining_effect_hours,
        dose_duration_hours
    ):
        if dose_duration_hours <= 0:
            raise ValueError("Invalid treatment duration")

        missing_hours = (
            required_effect_hours - max(0, remaining_effect_hours)
        )

        if missing_hours <= 0:
            return 0

        dose_count = int(
            (missing_hours + 0.000001) / dose_duration_hours
        )

        if (
            dose_count * dose_duration_hours
            < missing_hours - 0.000001
        ):
            dose_count += 1

        return dose_count

    @staticmethod
    def get_remaining_growth_hours(cell, crop):
        progress = cell.growth

        if progress < 0:
            progress = 0
        elif progress > 1:
            progress = 1

        return crop["growth_hours"] * (1 - progress)

    def get_treatment_dose_counts(self, cell, crop):
        remaining_growth_hours = self.get_remaining_growth_hours(
            cell, crop
        )

        required_effect_hours = (
            remaining_growth_hours /
            self.accelerant_speed_multiplier
        )

        accelerant_doses = self.get_required_dose_count(
            required_effect_hours,
            cell.accelerant_remaining,
            self.accelerant_duration_hours
        )

        fertilizer_doses = self.get_required_dose_count(
            required_effect_hours,
            cell.fertilizer_remaining,
            self.fertilizer_duration_hours
        )

        return accelerant_doses, fertilizer_doses

    def apply_growth_treatments(self, sector, crop):
        cell = self.machine.cell(sector)

        if cell is None or not cell.plant:
            return False
        if cell.status != "growing":
            return False

        accelerant_doses, fertilizer_doses = (
            self.get_treatment_dose_counts(cell, crop)
        )

        if self.logistics.get_slot_item_count(
            self.machine.input, self.accelerant_id
        ) < accelerant_doses:
            self.log(
                "Growth accelerant stock insufficient at " + sector +
                " required=" + str(accelerant_doses)
            )
            return False

        if self.logistics.get_slot_item_count(
            self.machine.input, self.fertilizer_id
        ) < fertilizer_doses:
            self.log(
                "Fertilizer stock insufficient at " + sector +
                " required=" + str(fertilizer_doses)
            )
            return False

        self.log(
            "Applying treatments at " + sector +
            " accelerant=" + str(accelerant_doses) +
            " fertilizer=" + str(fertilizer_doses)
        )

        for _ in range(accelerant_doses):
            result = self.jobs.submit_and_wait(
                "apply", sector, self.accelerant_id
            )
            if result is None or result.status != "ok":
                self.log(
                    "Growth accelerant application stopped at " + sector
                )
                return False

        # Re-read the cell because growth may have progressed during jobs.
        cell = self.machine.cell(sector)
        if cell is None or not cell.plant or cell.status != "growing":
            return False

        remaining_growth_hours = self.get_remaining_growth_hours(
            cell, crop
        )
        required_fertilizer_hours = (
            remaining_growth_hours /
            self.accelerant_speed_multiplier
        )

        fertilizer_doses = self.get_required_dose_count(
            required_fertilizer_hours,
            cell.fertilizer_remaining,
            self.fertilizer_duration_hours
        )

        if self.logistics.get_slot_item_count(
            self.machine.input, self.fertilizer_id
        ) < fertilizer_doses:
            self.log(
                "Fertilizer stock insufficient at " + sector +
                " required=" + str(fertilizer_doses)
            )
            return False

        for _ in range(fertilizer_doses):
            result = self.jobs.submit_and_wait(
                "apply", sector, self.fertilizer_id
            )
            if result is None or result.status != "ok":
                self.log(
                    "Fertilizer application stopped at " + sector
                )
                return False

        self.log(
            "Growth treatments completed at " + sector +
            " accelerant=" + str(accelerant_doses) +
            " fertilizer=" + str(fertilizer_doses)
        )
        return True
