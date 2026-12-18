# ==========================================
# CROP AUTOMATOR JOBS v1.0
# Submit and monitor Crop Automator jobs
# ==========================================


class CropAutomatorJobs:

    def __init__(self, machine, logistics, sleep_fn, log_fn=print):
        self.machine = machine
        self.logistics = logistics
        self.sleep_fn = sleep_fn
        self.log_fn = log_fn

    def log(self, message):
        self.log_fn("[CROP AUTOMATOR] " + str(message))

    def drain_results(self):
        while self.machine.result_count() > 0:
            result = self.machine.next_result()
            self.log(
                "Old result: " + str(result.action) +
                " " + str(result.sector) +
                " status=" + str(result.status)
            )

    def submit_and_wait(self, action, sector, item_id=None):
        if self.machine.queue_count() >= 50:
            self.log("Job queue full")
            return None

        if self.machine.result_count() >= 50:
            self.drain_results()

        try:
            if action == "harvest":
                receipt = self.machine.harvest(sector)
            elif action == "plant":
                receipt = self.machine.plant(sector, item_id)
            elif action == "apply":
                receipt = self.machine.apply(sector, item_id)
            else:
                self.log("Unknown job action: " + str(action))
                return None
        except Exception as error:
            self.log(
                "Job submission exception: " + action + " " +
                sector + " " + str(error)
            )
            return None

        if receipt is None:
            self.log("Job submission returned None")
            return None

        if receipt.status != "queued":
            self.log(
                "Job rejected: " + action + " " + sector +
                " status=" + str(receipt.status)
            )
            return None

        job_id = receipt.job_id

        while self.machine.result_count() <= 0:
            machine_status = self.machine.status()

            if machine_status in (
                "not_placed",
                "no_power",
                "no_seed",
                "no_material",
                "output_full",
                "results_full",
            ):
                self.log(
                    "Job blocked: " + action + " " + sector +
                    " machine_status=" + str(machine_status)
                )
                try:
                    self.machine.cancel_job(job_id)
                except Exception:
                    pass
                return None

            self.sleep_fn(1)

        result = self.machine.next_result()

        if result.job_id != job_id:
            self.log(
                "Job result mismatch: expected=" + str(job_id) +
                " received=" + str(result.job_id)
            )
            return None

        if result.status != "ok":
            self.log(
                "Job failed: " + action + " " + sector +
                " status=" + str(result.status) +
                " message=" + str(result.message)
            )
            return result

        return result

    def harvest_at(self, sector, crop_code, crop_config, outpost_id):
        cell = self.machine.cell(sector)

        if cell is None or cell.status != "mature":
            return False

        expected_plant = crop_config[crop_code]["seed_id"][5:]
        if cell.plant != expected_plant:
            self.log(
                "Crop mismatch. Skipping " + sector +
                " expected=" + expected_plant +
                " actual=" + str(cell.plant)
            )
            return False

        forage_count = cell.forage
        if forage_count <= 0:
            self.log("No forage available at " + sector)
            return False

        if not self.logistics.ensure_output_space(
            forage_count, outpost_id
        ):
            self.log(
                "Harvest postponed because output is full: " + sector
            )
            return False

        result = self.submit_and_wait("harvest", sector)
        if result is None:
            return False

        if result.status == "partial":
            self.log(
                "WARNING: Partial harvest at " + sector +
                " discarded=" + str(result.discarded)
            )
        elif result.status != "ok":
            self.log(
                "Harvest did not complete at " + sector +
                " status=" + str(result.status)
            )
            return False

        self.log(
            "Harvest completed at " + sector +
            " collected=" + str(result.collected)
        )
        return True
