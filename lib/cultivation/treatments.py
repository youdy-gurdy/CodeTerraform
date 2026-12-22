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

    def get_remaining_real_growth_hours(self, cell, crop):
        remaining_growth_hours = self.get_remaining_growth_hours(
            cell, crop
        )

        multiplier = self.accelerant_speed_multiplier
        if multiplier <= 0:
            raise ValueError("Invalid accelerant speed multiplier")

        accelerant_remaining = max(
            0, cell.accelerant_remaining
        )

        accelerated_real_hours = min(
            accelerant_remaining,
            remaining_growth_hours / multiplier
        )

        normal_growth_hours = max(
            0,
            remaining_growth_hours -
            accelerated_real_hours * multiplier
        )

        return accelerated_real_hours + normal_growth_hours

    def get_required_accelerant_doses(self, cell, crop):
        remaining_growth_hours = self.get_remaining_growth_hours(
            cell, crop
        )

        required_accelerant_hours = (
            remaining_growth_hours /
            self.accelerant_speed_multiplier
        )

        return self.get_required_dose_count(
            required_accelerant_hours,
            cell.accelerant_remaining,
            self.accelerant_duration_hours
        )

    def apply_growth_treatments(self, sector, crop):
        cell = self.machine.cell(sector)

        if cell is None or not cell.plant:
            return False
        if cell.status != "growing":
            return False

        accelerant_doses = self.get_required_accelerant_doses(
            cell, crop
        )

        available_accelerant = self.logistics.get_slot_item_count(
            self.machine.input, self.accelerant_id
        )

        accelerant_to_apply = min(
            accelerant_doses,
            available_accelerant
        )

        if accelerant_to_apply < accelerant_doses:
            self.log(
                "Growth accelerant insufficient at " + sector +
                " required=" + str(accelerant_doses) +
                " available=" + str(available_accelerant)
            )

        applied_accelerant = 0

        for _ in range(accelerant_to_apply):
            result = self.jobs.submit_and_wait(
                "apply", sector, self.accelerant_id
            )

            if result is None or result.status != "ok":
                self.log(
                    "Growth accelerant application stopped at " + sector
                )
                break

            applied_accelerant += 1

        # Re-read the cell to use the actual remaining accelerant effect.
        cell = self.machine.cell(sector)

        if cell is None or not cell.plant or cell.status != "growing":
            return False

        remaining_real_growth_hours = (
            self.get_remaining_real_growth_hours(cell, crop)
        )

        fertilizer_doses = self.get_required_dose_count(
            remaining_real_growth_hours,
            cell.fertilizer_remaining,
            self.fertilizer_duration_hours
        )

        available_fertilizer = self.logistics.get_slot_item_count(
            self.machine.input, self.fertilizer_id
        )

        fertilizer_to_apply = min(
            fertilizer_doses,
            available_fertilizer
        )

        if fertilizer_to_apply < fertilizer_doses:
            self.log(
                "Fertilizer insufficient at " + sector +
                " required=" + str(fertilizer_doses) +
                " available=" + str(available_fertilizer)
            )

        self.log(
            "Applying treatments at " + sector +
            " accelerant=" + str(applied_accelerant) +
            " fertilizer=" + str(fertilizer_to_apply)
        )

        applied_fertilizer = 0

        for _ in range(fertilizer_to_apply):
            result = self.jobs.submit_and_wait(
                "apply", sector, self.fertilizer_id
            )

            if result is None or result.status != "ok":
                self.log(
                    "Fertilizer application stopped at " + sector
                )
                break

            applied_fertilizer += 1

        self.log(
            "Growth treatments completed at " + sector +
            " accelerant=" + str(applied_accelerant) +
            " fertilizer=" + str(applied_fertilizer)
        )

        return True
