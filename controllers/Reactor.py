# ==========================================
# REACTOR CONTROLLER v1.0
#
# DESIGN:
# - Estimate reactor thermal dynamics using
#   online linear regression.
# - Use a first-order thermal model:
#
#       dT/dt = k * H - lambda * T + b
#
#   where:
#       T      = Reactor temperature
#       H      = Reactor HEAT input
#       k      = Heating coefficient
#       lambda = Heat loss coefficient
#       b      = Thermal model intercept
#
# - Model the reactor's exponential thermal
#   response under constant HEAT:
#
#       T(t) = T_inf + (T0 - T_inf) * exp(-lambda * t)
#
#       T_inf = (k * H + b) / lambda
#
# - Calibrate target HEAT independently using
#   120 consecutive stable temperature samples.
# - Control temperature using temperature error
#   and predicted temperature change.
# - Apply stronger HEAT reduction when temperature
#   is predicted to exceed the target.
# - Preserve the calibrated thermal model across
#   12-hour transitions and refresh it using
#   validated post-transition measurements.
# - Protect the reactor against overheating,
#   coolant loss, and fuel depletion.
# ==========================================

from storage.logistics.transfer import execute_transfer


# ==========================================
# CONFIGURATION
# ==========================================

POLL_INTERVAL = 0.1

TARGET_TEMPERATURE = 900.0
MAX_HEAT = 1.0

EMERGENCY_TEMPERATURE = 940.0
HIGH_TEMPERATURE_BRAKE = 920.0
HIGH_TEMPERATURE_RECOVERY = 910.0

RAPID_WARMUP_TARGET = 880.0
RECOVERY_TEMPERATURE = 600.0

RATE_SAMPLE_INTERVAL = 0.25
CONTROL_INTERVAL = 0.25
TEMPERATURE_RATE_ALPHA = 0.35
RATE_HISTORY_SIZE = 120

# Optional online regression requirements.
MIN_REGRESSION_FIT = 0.80
MIN_HEAT_RANGE = 0.05
MIN_TEMPERATURE_RANGE = 5.0
MIN_HEAT_COEFFICIENT = 0.000001

# Stable target HEAT calibration.
TARGET_SAMPLE_SIZE = 120

STABLE_MIN_TEMPERATURE = 899.0
STABLE_MAX_TEMPERATURE = 901.0

STABLE_MAX_RATE_PER_GAME_HOUR = 0.5
STABLE_MAX_HEAT_RANGE = 0.02

# Fine control.
FINE_CONTROL_GAIN = 0.20
FINE_CONTROL_LOOKAHEAD_HOURS = 0.05

# Temporary control before the first model is calibrated.
BOOTSTRAP_CONTROL_GAIN = 0.001
BOOTSTRAP_LOOKAHEAD_SECONDS = 5.0

# Asymmetric correction:
# Apply stronger correction when the predicted temperature
# is above the target, without changing the target HEAT.
OVERTEMP_CORRECTION_MULTIPLIER = 1.5

# Ignore only extremely small HEAT changes.
HEAT_CHANGE_DEADBAND = 0.00002

# 12-hour transition control.
TRANSITION_LOOKAHEAD_SECONDS = 5.0
TRANSITION_BRAKE_MARGIN = 5.0
TRANSITION_BRAKE_GAIN = 0.01

# High-temperature brake release requires a stable temperature rate.
HIGH_TEMPERATURE_RELEASE_RATE = 0.5
HIGH_TEMPERATURE_RELEASE_SAMPLES = 3

FUEL_BUFFER_CAPACITY = 3
FUEL_ITEM_ID = "fuel_rod"

WATER_TANK_TYPE = "bulk_liquid_reservoir"
LEAD_CASK_TYPE = "lead_cask"

FUEL_CHECK_INTERVAL = 10.0


# ==========================================
# STATE
# ==========================================

clock = get_component("clock")

last_loop_time = clock.elapsed_seconds()

fuel_check_elapsed = 0.0
control_elapsed = 0.0

rate_window_elapsed = 0.0
rate_window_start_temperature = None
smoothed_temperature_rate = 0.0

# Each entry:
# (timestamp, temperature, heat, rate_per_second)
rate_history = []

# Stable target HEAT samples.
# Each entry:
# (timestamp, temperature, heat, rate_per_second)
target_heat_samples = []

last_target_sample_timestamp = None

# Optional thermal model.
temperature_coefficient = None

# Measured target HEAT.
target_heat = None

rapid_warmup_complete = False
high_temperature_braking = False
high_temperature_release_samples = 0

# True during 12-hour target HEAT recalibration.
transition_recalibration_active = False
transition_model_refresh_pending = False

# HEAT at the beginning of a 12-hour transition.
transition_start_heat = None

last_halfday_index = None
last_processed_rate_timestamp = None

last_water_warning = False
last_fuel_warning = False

overheat_recovery_pending = False
cooldown_message_reported = False

last_reported_status = None


# ==========================================
# HELPERS
# ==========================================

def clamp(value, minimum, maximum):
    return max(minimum, min(maximum, value))


def result_field(result, key, default=None):
    if isinstance(result, dict):
        return result.get(key, default)

    return getattr(result, key, default)


def get_halfday_index():
    day = clock.get_day()
    hour = clock.get_time()[0]

    return (day - 1) * 2 + (1 if hour >= 12 else 0)


def set_status(message, level="info"):
    try:
        self.set_status(message, level)
    except Exception:
        pass


def reset_rate_measurement(temperature):
    global rate_window_start_temperature
    global rate_window_elapsed
    global smoothed_temperature_rate
    global rate_history
    global last_processed_rate_timestamp

    rate_window_start_temperature = temperature
    rate_window_elapsed = 0.0
    smoothed_temperature_rate = 0.0

    rate_history = []
    last_processed_rate_timestamp = None


def rebase_rate_measurement(temperature):
    # A half-day boundary starts a completely new measurement window.
    # The previous thermal model is retained separately until a
    # validated post-transition regression is available.
    reset_rate_measurement(temperature)


def reset_target_calibration():
    global target_heat_samples
    global last_target_sample_timestamp

    target_heat_samples = []
    last_target_sample_timestamp = None


def reset_calibration(reason, preserve_operating_state=False):
    global temperature_coefficient
    global target_heat
    global rapid_warmup_complete
    global transition_recalibration_active
    global transition_start_heat
    global transition_model_refresh_pending

    if preserve_operating_state:
        # Preserve the existing thermal model and target HEAT.
        # Preserve the current operating HEAT.
        # Only reset the target HEAT sample window.

        reset_target_calibration()

        rebase_rate_measurement(self.temperature())

        rapid_warmup_complete = True

        transition_recalibration_active = True
        transition_start_heat = self.heat()
        transition_model_refresh_pending = (
            temperature_coefficient is not None
        )

    else:
        # Full reset for startup / overheat recovery.

        temperature_coefficient = None
        target_heat = None

        rapid_warmup_complete = False

        transition_recalibration_active = False
        transition_start_heat = None
        transition_model_refresh_pending = False

        reset_target_calibration()
        reset_rate_measurement(self.temperature())

    print("REACTOR CALIBRATION RESET:", reason)


def get_temperature_rate_per_game_hour():
    seconds_per_hour = clock.real_seconds_per_hour()

    if seconds_per_hour <= 0:
        return 0.0

    return smoothed_temperature_rate * seconds_per_hour


def set_heat(value, reason):
    value = clamp(value, 0.0, MAX_HEAT)

    current = self.heat()

    if abs(value - current) < HEAT_CHANGE_DEADBAND:
        return True

    result = self.set_heat(value)

    if result_field(result, "status") != "ok":
        print(
            "REACTOR HEAT SET FAILED:",
            result_field(result, "message", result)
        )
        return False

    print(
        "REACTOR HEAT CHANGE:",
        "TEMP:", round(self.temperature(), 2),
        "C | HEAT:", round(current, 5),
        "->", round(value, 5),
        "| REASON:", reason
    )

    return True


# ==========================================
# WATER
# ==========================================

def find_water_tank():
    for ref in self.outpost.buildings(WATER_TANK_TYPE):
        tank = get_component(ref.id)

        if tank is None:
            continue

        try:
            if tank.fluid() == "water":
                return tank.id
        except Exception:
            pass

    return None


def ensure_water_connection():
    global last_water_warning

    tank_id = find_water_tank()

    if tank_id is None:
        if not last_water_warning:
            print("REACTOR WARNING: NO LOCAL LARGE WATER TANK")
            last_water_warning = True

        return False

    try:
        if self.water_in.connected_id() == tank_id:
            last_water_warning = False
            return True
    except Exception:
        pass

    result = self.water_in.connect(tank_id)

    if result_field(result, "status") != "ok":
        if not last_water_warning:
            print(
                "REACTOR WATER CONNECTION FAILED:",
                tank_id,
                result_field(result, "message", result)
            )
            last_water_warning = True

        return False

    try:
        connected = self.water_in.connected_id() == tank_id
    except Exception:
        connected = False

    if not connected:
        if not last_water_warning:
            print(
                "REACTOR WATER CONNECTION VERIFICATION FAILED:",
                tank_id
            )
            last_water_warning = True

        return False

    print("REACTOR WATER CONNECTED:", tank_id)

    last_water_warning = False
    return True


# ==========================================
# FUEL
# ==========================================

def get_input_count():
    try:
        return self.input.count()
    except Exception as error:
        print("REACTOR INPUT COUNT ERROR:", str(error))
        return 0


def get_input_capacity():
    try:
        return self.input.capacity()
    except Exception:
        return 0


def find_fuel_cask():
    for ref in self.outpost.buildings(LEAD_CASK_TYPE):
        cask = get_component(ref.id)

        if cask is None:
            continue

        try:
            if (
                cask.material() == FUEL_ITEM_ID
                and cask.count(FUEL_ITEM_ID) > 0
            ):
                return cask
        except Exception:
            pass

    return None


def supply_fuel():
    global last_fuel_warning

    current = get_input_count()
    capacity = get_input_capacity()

    if capacity <= 0:
        return current > 0

    target = min(FUEL_BUFFER_CAPACITY, capacity)
    quantity = target - current

    if quantity <= 0:
        last_fuel_warning = False
        return True

    cask = find_fuel_cask()

    if cask is None:
        if current <= 0 and not last_fuel_warning:
            print(
                "REACTOR WARNING:",
                "NO FUEL RODS IN LOCAL LEAD CASK"
            )
            last_fuel_warning = True

        return current > 0

    try:
        quantity = min(
            quantity,
            cask.count(FUEL_ITEM_ID)
        )
    except Exception as error:
        print("REACTOR LEAD CASK READ ERROR:", str(error))
        return current > 0

    if quantity <= 0:
        return current > 0

    result = execute_transfer(
        cask.id,
        self.id,
        FUEL_ITEM_ID,
        quantity,
        None,
        local_input_slot=self.input
    )

    success = result_field(result, "success", False)

    if not success and result_field(result, "status") == "ok":
        success = True

    if not success:
        if not last_fuel_warning:
            print(
                "REACTOR FUEL TRANSFER FAILED:",
                result_field(result, "status"),
                result_field(result, "message")
            )
            last_fuel_warning = True

        return get_input_count() > 0

    print(
        "REACTOR FUEL RECEIVED:",
        result_field(result, "moved", 0),
        "| BUFFER:", get_input_count(), "/", target
    )

    last_fuel_warning = False
    return get_input_count() > 0


# ==========================================
# TEMPERATURE RATE MEASUREMENT
# ==========================================

def update_temperature_rate(elapsed):
    global rate_window_start_temperature
    global rate_window_elapsed
    global smoothed_temperature_rate
    global rate_history

    temperature = self.temperature()

    if rate_window_start_temperature is None:
        reset_rate_measurement(temperature)
        return

    rate_window_elapsed += elapsed

    if rate_window_elapsed < RATE_SAMPLE_INTERVAL:
        return

    interval = rate_window_elapsed

    if interval <= 0:
        return

    raw_rate = (
        temperature - rate_window_start_temperature
    ) / interval

    smoothed_temperature_rate = (
        smoothed_temperature_rate * (1.0 - TEMPERATURE_RATE_ALPHA)
        + raw_rate * TEMPERATURE_RATE_ALPHA
    )

    rate_history.append(
        (
            clock.elapsed_seconds(),
            temperature,
            self.heat(),
            smoothed_temperature_rate
        )
    )

    if len(rate_history) > RATE_HISTORY_SIZE:
        rate_history.pop(0)

    rate_window_start_temperature = temperature
    rate_window_elapsed = 0.0


# ==========================================
# STABLE TARGET HEAT CALIBRATION
# ==========================================

def update_target_heat_calibration():
    global target_heat
    global target_heat_samples
    global last_target_sample_timestamp
    global transition_recalibration_active
    global transition_start_heat

    if len(rate_history) == 0:
        return False

    sample = rate_history[-1]

    timestamp = sample[0]
    temperature = sample[1]
    heat = sample[2]
    rate_per_second = sample[3]

    if timestamp == last_target_sample_timestamp:
        return False

    last_target_sample_timestamp = timestamp

    rate_per_game_hour = (
        rate_per_second * clock.real_seconds_per_hour()
    )

    # Reject samples outside the stable temperature range.

    if (
        temperature < STABLE_MIN_TEMPERATURE
        or temperature > STABLE_MAX_TEMPERATURE
    ):
        target_heat_samples = []
        return False

    # Reject samples while temperature is still moving.

    if abs(rate_per_game_hour) > STABLE_MAX_RATE_PER_GAME_HOUR:
        target_heat_samples = []
        return False

    # Do not collect samples while high-temperature braking.

    if high_temperature_braking:
        target_heat_samples = []
        return False

    target_heat_samples.append(
        (
            timestamp,
            temperature,
            heat,
            rate_per_second
        )
    )

    if len(target_heat_samples) > TARGET_SAMPLE_SIZE:
        target_heat_samples.pop(0)

    sample_count = len(target_heat_samples)

    if sample_count < TARGET_SAMPLE_SIZE:
        return False

    heats = [
        item[2]
        for item in target_heat_samples
    ]

    heat_range = max(heats) - min(heats)

    # A large HEAT spread means the operating point
    # has not settled sufficiently.

    if heat_range > STABLE_MAX_HEAT_RANGE:
        return False

    candidate_target = sum(heats) / len(heats)

    if candidate_target < 0.0 or candidate_target > MAX_HEAT:
        print(
            "REACTOR TARGET HEAT CALIBRATION REJECTED:",
            "INVALID TARGET:", round(candidate_target, 5)
        )

        reset_target_calibration()
        return False

    previous_target = target_heat

    average_temperature = (
        sum(item[1] for item in target_heat_samples)
        / len(target_heat_samples)
    )

    target_heat = candidate_target

    was_transition = transition_recalibration_active

    transition_recalibration_active = False
    transition_start_heat = None

    reset_target_calibration()

    print("==========================================")

    if previous_target is None:
        print("REACTOR INITIAL TARGET HEAT CALIBRATED")
    elif was_transition:
        print("REACTOR 12-HOUR TARGET HEAT RECALIBRATED")
    else:
        print("REACTOR TARGET HEAT RECALIBRATED")

    print(
        "PREVIOUS TARGET HEAT:",
        (
            round(previous_target, 5)
            if previous_target is not None
            else "NONE"
        )
    )

    print(
        "NEW TARGET HEAT:",
        round(target_heat, 5)
    )

    print("SAMPLES:", sample_count)

    print(
        "AVERAGE TEMPERATURE:",
        round(average_temperature, 4)
    )

    print(
        "HEAT RANGE:",
        round(heat_range, 6)
    )

    print(
        "MAXIMUM ACCEPTED RATE:",
        STABLE_MAX_RATE_PER_GAME_HOUR,
        "C/GAME HOUR"
    )

    print("==========================================")

    return True


# ==========================================
# OPTIONAL ONLINE THERMAL MODEL
#
# dT/dt = k * HEAT - lambda * TEMP + intercept
#
# The model supplies k and lambda for fine control.
# It does NOT determine or overwrite target_heat.
# ==========================================

def estimate_thermal_model():
    if len(rate_history) < RATE_HISTORY_SIZE:
        return None

    heats = [sample[2] for sample in rate_history]
    temperatures = [sample[1] for sample in rate_history]
    rates = [sample[3] for sample in rate_history]

    heat_range = max(heats) - min(heats)

    temperature_range = (
        max(temperatures) - min(temperatures)
    )

    if heat_range < MIN_HEAT_RANGE:
        return None

    if temperature_range < MIN_TEMPERATURE_RANGE:
        return None

    mean_heat = sum(heats) / len(heats)

    mean_temperature = (
        sum(temperatures) / len(temperatures)
    )

    mean_rate = sum(rates) / len(rates)

    centered_heat = [
        value - mean_heat for value in heats
    ]

    centered_temperature = [
        value - mean_temperature for value in temperatures
    ]

    centered_rate = [
        value - mean_rate for value in rates
    ]

    hh = 0.0
    ht = 0.0
    tt = 0.0

    hr = 0.0
    tr = 0.0

    for index in range(len(rate_history)):
        h = centered_heat[index]
        t = centered_temperature[index]
        r = centered_rate[index]

        hh += h * h
        ht += h * t
        tt += t * t

        hr += h * r
        tr += t * r

    determinant = hh * tt - ht * ht

    if abs(determinant) < 0.0000000001:
        return None

    heating_coefficient = (
        hr * tt - tr * ht
    ) / determinant

    temperature_slope = (
        tr * hh - hr * ht
    ) / determinant

    intercept = (
        mean_rate
        - heating_coefficient * mean_heat
        - temperature_slope * mean_temperature
    )

    heat_loss = -temperature_slope

    if heating_coefficient <= MIN_HEAT_COEFFICIENT:
        return None

    if heat_loss <= 0:
        return None

    predicted_rates = []

    for index in range(len(rate_history)):
        predicted = (
            heating_coefficient * heats[index]
            + temperature_slope * temperatures[index]
            + intercept
        )

        predicted_rates.append(predicted)

    total_variation = 0.0
    residual_variation = 0.0

    for index in range(len(rates)):
        total_variation += (
            rates[index] - mean_rate
        ) ** 2

        residual_variation += (
            rates[index] - predicted_rates[index]
        ) ** 2

    if total_variation <= 0:
        return None

    fit = 1.0 - (
        residual_variation / total_variation
    )

    if fit < MIN_REGRESSION_FIT:
        return None

    return (
        heating_coefficient,
        heat_loss,
        intercept,
        fit,
        heat_range,
        temperature_range
    )


# ==========================================
# ONLINE CALIBRATION UPDATE
# ==========================================

def update_coefficient():
    global temperature_coefficient
    global last_processed_rate_timestamp
    global transition_model_refresh_pending

    # Target HEAT calibration is independent
    # of the optional thermal regression.

    update_target_heat_calibration()

    if len(rate_history) < RATE_HISTORY_SIZE:
        return

    latest_timestamp = rate_history[-1][0]

    if latest_timestamp == last_processed_rate_timestamp:
        return

    last_processed_rate_timestamp = latest_timestamp

    # Keep the existing model during a 12-hour transition.
    # A replacement is considered only from the freshly reset
    # post-transition history and is installed only after validation.

    if (
        temperature_coefficient is not None
        and not transition_model_refresh_pending
    ):
        return

    model = estimate_thermal_model()

    if model is None:
        return

    (
        heating_coefficient,
        heat_loss,
        intercept,
        fit,
        heat_range,
        temperature_range
    ) = model

    replacing_model = temperature_coefficient is not None

    temperature_coefficient = heating_coefficient

    transition_model_refresh_pending = False

    print("==========================================")

    if replacing_model:
        print("REACTOR THERMAL MODEL REFRESHED")
    else:
        print("REACTOR THERMAL MODEL CALIBRATED")

    print(
        "HEATING COEFFICIENT:",
        round(temperature_coefficient, 8)
    )

    print(
        "HEAT LOSS COEFFICIENT:",
        round(heat_loss, 8)
    )

    print(
        "MODEL INTERCEPT:",
        round(intercept, 8)
    )

    print(
        "REGRESSION FIT:",
        round(fit, 5)
    )

    print(
        "HEAT RANGE:",
        round(heat_range, 5)
    )

    print(
        "TEMPERATURE RANGE:",
        round(temperature_range, 3)
    )

    print(
        "MEASURED TARGET HEAT:",
        (
            round(target_heat, 5)
            if target_heat is not None
            else "STILL CALIBRATING"
        )
    )

    print("==========================================")


# ==========================================
# 12-HOUR TRANSITION
# ==========================================

def check_halfday_transition():
    global last_halfday_index

    current_index = get_halfday_index()

    if last_halfday_index is None:
        last_halfday_index = current_index
        return False

    if current_index == last_halfday_index:
        return False

    previous_index = last_halfday_index
    last_halfday_index = current_index

    # Preserve:
    # - Existing thermal model
    # - Existing target HEAT
    # - Current operating HEAT
    # - Rapid warm-up state
    #
    # Start a clean rate history for the new internal-state period.

    previous_rate = get_temperature_rate_per_game_hour()

    reset_calibration(
        "12-hour internal state transition",
        preserve_operating_state=True
    )

    print(
        "REACTOR INTERNAL STATE PERIOD CHANGED:",
        previous_index,
        "->",
        current_index
    )

    print(
        "REACTOR TRANSITION CONTROL:",
        "START HEAT:",
        round(transition_start_heat, 5),
        "| PREVIOUS TARGET HEAT:",
        (
            round(target_heat, 5)
            if target_heat is not None
            else "NOT CALIBRATED"
        ),
        "| CURRENT RATE:",
        round(previous_rate, 3),
        "C/GAME HOUR"
    )

    return True


# ==========================================
# BOOTSTRAP CONTROL
# ==========================================

def calculate_bootstrap_heat():
    temperature = self.temperature()
    current_heat = self.heat()

    if temperature < RAPID_WARMUP_TARGET:
        return MAX_HEAT

    temperature_error = (
        TARGET_TEMPERATURE - temperature
    )

    predicted_error = (
        temperature_error
        - smoothed_temperature_rate
        * BOOTSTRAP_LOOKAHEAD_SECONDS
    )

    # Strengthen only the correction that reduces HEAT.
    if predicted_error < 0:
        predicted_error *= OVERTEMP_CORRECTION_MULTIPLIER

    adjustment = (
        predicted_error * BOOTSTRAP_CONTROL_GAIN
    )

    return clamp(
        current_heat + adjustment,
        0.0,
        MAX_HEAT
    )


# ==========================================
# TRANSITION CONTROL
# ==========================================

def calculate_transition_heat(adjusted_heat):
    current_heat = self.heat()
    temperature = self.temperature()

    predicted_temperature = (
        temperature
        + smoothed_temperature_rate
        * TRANSITION_LOOKAHEAD_SECONDS
    )

    predictive_brake_temperature = (
        HIGH_TEMPERATURE_BRAKE
        - TRANSITION_BRAKE_MARGIN
    )

    if predicted_temperature > predictive_brake_temperature:
        excess = (
            predicted_temperature
            - predictive_brake_temperature
        )

        reduction = excess * TRANSITION_BRAKE_GAIN

        adjusted_heat = min(
            adjusted_heat,
            current_heat - reduction
        )

    # Do not clamp the total HEAT deviation around the old operating
    # point. The old fixed +/-0.02 window prevented the controller
    # from responding to a changed thermal balance after the boundary.
    #
    # The existing predictive reduction remains active during the
    # transition. Normal fine/bootstrap control is otherwise unchanged.

    return clamp(
        adjusted_heat,
        0.0,
        MAX_HEAT
    )


# ==========================================
# MODEL-BASED FINE CONTROL
# ==========================================

def calculate_fine_control_heat():
    # Without a target HEAT or a valid heating coefficient,
    # continue using the proven bootstrap controller.

    if target_heat is None:
        return calculate_bootstrap_heat()

    if temperature_coefficient is None:
        return calculate_bootstrap_heat()

    temperature = self.temperature()

    temperature_error = (
        TARGET_TEMPERATURE - temperature
    )

    rate_per_game_hour = (
        get_temperature_rate_per_game_hour()
    )

    temperature_correction = (
        temperature_error
        * FINE_CONTROL_GAIN
        / temperature_coefficient
    )

    predicted_temperature_change = (
        rate_per_game_hour
        * FINE_CONTROL_LOOKAHEAD_HOURS
    )

    rate_correction = (
        predicted_temperature_change
        / temperature_coefficient
    )

    # Combine temperature and rate corrections first.
    # Apply the asymmetric multiplier only when the net correction
    # requests a reduction in HEAT.
    net_correction = (
        temperature_correction
        - rate_correction
    )

    if net_correction < 0:
        net_correction *= OVERTEMP_CORRECTION_MULTIPLIER

    adjusted_heat = (
        target_heat + net_correction
    )

    return clamp(
        adjusted_heat,
        0.0,
        MAX_HEAT
    )


# ==========================================
# TEMPERATURE CONTROL
# ==========================================

def control_heating():
    global rapid_warmup_complete
    global high_temperature_braking
    global high_temperature_release_samples

    temperature = self.temperature()

    if temperature >= HIGH_TEMPERATURE_BRAKE:
        if not high_temperature_braking:
            high_temperature_release_samples = 0

        high_temperature_braking = True

    if high_temperature_braking:
        rate_per_game_hour = (
            get_temperature_rate_per_game_hour()
        )

        if temperature > HIGH_TEMPERATURE_RECOVERY:
            high_temperature_release_samples = 0
            set_heat(
                0.0,
                "high temperature braking"
            )
            return

        if (
            abs(rate_per_game_hour)
            > HIGH_TEMPERATURE_RELEASE_RATE
        ):
            high_temperature_release_samples = 0
            set_heat(
                0.0,
                "high temperature brake waiting for thermal stability"
            )
            return

        high_temperature_release_samples += 1

        if (
            high_temperature_release_samples
            < HIGH_TEMPERATURE_RELEASE_SAMPLES
        ):
            set_heat(
                0.0,
                "high temperature brake confirming stability"
            )
            return

        high_temperature_braking = False
        high_temperature_release_samples = 0

        print(
            "REACTOR HIGH TEMPERATURE BRAKE RELEASED:",
            round(temperature, 2),
            "C | RATE:",
            round(rate_per_game_hour, 3),
            "C/GAME HOUR"
        )

    if not rapid_warmup_complete:
        if temperature < RAPID_WARMUP_TARGET:
            set_heat(
                MAX_HEAT,
                "rapid warm-up"
            )
            return

        rapid_warmup_complete = True

        print(
            "REACTOR RAPID WARM-UP COMPLETE:",
            "TEMP:", round(temperature, 2),
            "C | TARGET HEAT READY:", target_heat is not None
        )

    adjusted_heat = calculate_fine_control_heat()

    if transition_recalibration_active:
        adjusted_heat = calculate_transition_heat(
            adjusted_heat
        )

    if temperature_coefficient is None:
        set_heat(
            adjusted_heat,
            "bootstrap temperature and rate control"
        )
    else:
        set_heat(
            adjusted_heat,
            "online model temperature and rate control"
        )


# ==========================================
# OVERHEAT RECOVERY
# ==========================================

def handle_overheat():
    global overheat_recovery_pending
    global cooldown_message_reported

    temperature = self.temperature()

    if temperature > RECOVERY_TEMPERATURE:
        set_heat(0.0, "overheat recovery")
        return False

    if not cooldown_message_reported:
        print(
            "REACTOR COOLDOWN COMPLETE:",
            round(temperature, 2),
            "C"
        )
        cooldown_message_reported = True

    overheat_recovery_pending = True
    return False


def restart_after_overheat(water_ready, fuel_ready):
    global overheat_recovery_pending
    global cooldown_message_reported
    global rapid_warmup_complete

    if self.temperature() > RECOVERY_TEMPERATURE:
        return False

    if self.status() == "overheated":
        return False

    if not water_ready or not fuel_ready:
        return False

    reset_calibration("overheat recovery")

    rapid_warmup_complete = False

    startup_heat = calculate_bootstrap_heat()

    if not set_heat(
        startup_heat,
        "restart using online calibration bootstrap"
    ):
        return False

    overheat_recovery_pending = False
    cooldown_message_reported = False

    print(
        "REACTOR CONTROL RESUMED:",
        "HEAT:", round(startup_heat, 5)
    )

    return True


# ==========================================
# MAIN
# ==========================================

def run():
    global last_loop_time
    global last_halfday_index
    global fuel_check_elapsed
    global control_elapsed
    global overheat_recovery_pending
    global last_reported_status

    print("==========================================")
    print("REACTOR CONTROLLER START:", self.id)
    print("OUTPOST:", self.outpost.id)
    print("CONTROLLER VERSION: 1.0")

    print(
        "CONTROL MODE:",
        "STABLE TARGET HEAT CALIBRATION",
        "-> RAPID WARM-UP",
        "-> TEMPERATURE/RATE CONTROL"
    )

    print("TARGET TEMPERATURE:", TARGET_TEMPERATURE)

    print("RATE SAMPLE INTERVAL:", RATE_SAMPLE_INTERVAL)
    print("RATE HISTORY SAMPLES:", RATE_HISTORY_SIZE)

    print("TARGET CALIBRATION SAMPLES:", TARGET_SAMPLE_SIZE)

    print(
        "STABLE TEMPERATURE RANGE:",
        STABLE_MIN_TEMPERATURE,
        "->",
        STABLE_MAX_TEMPERATURE
    )

    print(
        "STABLE RATE LIMIT:",
        STABLE_MAX_RATE_PER_GAME_HOUR
    )

    print(
        "STABLE HEAT RANGE LIMIT:",
        STABLE_MAX_HEAT_RANGE
    )

    print("RAPID WARM-UP TARGET:", RAPID_WARMUP_TARGET)

    print("HIGH TEMPERATURE BRAKE:", HIGH_TEMPERATURE_BRAKE)
    print("EMERGENCY TEMPERATURE:", EMERGENCY_TEMPERATURE)
    print("RECOVERY TEMPERATURE:", RECOVERY_TEMPERATURE)

    print(
        "HIGH TEMPERATURE RELEASE RATE:",
        HIGH_TEMPERATURE_RELEASE_RATE
    )

    print(
        "HIGH TEMPERATURE RELEASE SAMPLES:",
        HIGH_TEMPERATURE_RELEASE_SAMPLES
    )

    print(
        "HEAT CHANGE DEADBAND:",
        HEAT_CHANGE_DEADBAND
    )

    print(
        "OVERTEMP CORRECTION MULTIPLIER:",
        OVERTEMP_CORRECTION_MULTIPLIER
    )

    print("==========================================")

    set_status("Reactor controller starting")

    last_halfday_index = get_halfday_index()

    now = clock.get_time()

    print(
        "REACTOR CLOCK:",
        "DAY:", clock.get_day(),
        "| TIME:", now[0], ":", now[1], ":", now[2],
        "| HALF-DAY INDEX:", last_halfday_index
    )

    water_ready = ensure_water_connection()

    if water_ready:
        print("REACTOR WATER CONNECTION READY")

    supply_fuel()

    fuel_ready = get_input_count() > 0

    if fuel_ready:
        print(
            "REACTOR FUEL SUPPLY READY:",
            get_input_count(),
            "/",
            get_input_capacity()
        )

    status = self.status()
    temperature = self.temperature()

    if water_ready and fuel_ready and status != "overheated":
        reset_rate_measurement(temperature)
        reset_target_calibration()

        if temperature < RAPID_WARMUP_TARGET:
            startup_heat = MAX_HEAT
        else:
            startup_heat = calculate_bootstrap_heat()

        set_heat(
            startup_heat,
            "startup stable target HEAT calibration"
        )

        print(
            "REACTOR TARGET HEAT CALIBRATION STARTED:",
            "TEMP:", round(temperature, 2),
            "| STARTUP HEAT:", round(startup_heat, 5)
        )

    else:
        print(
            "REACTOR STARTUP BLOCKED:",
            "WATER READY:", water_ready,
            "| FUEL READY:", fuel_ready,
            "| STATUS:", status
        )

        set_heat(
            0.0,
            "startup requirements unavailable"
        )

    last_loop_time = clock.elapsed_seconds()

    while True:
        try:
            now = clock.elapsed_seconds()

            elapsed = max(
                0.0,
                now - last_loop_time
            )

            last_loop_time = now

            check_halfday_transition()

            water_ready = ensure_water_connection()

            fuel_check_elapsed += elapsed

            if fuel_check_elapsed >= FUEL_CHECK_INTERVAL:
                supply_fuel()
                fuel_check_elapsed = 0.0

            fuel_ready = get_input_count() > 0
            reactor_status = self.status()

            if reactor_status != last_reported_status:
                print(
                    "REACTOR STATE CHANGED:",
                    last_reported_status,
                    "->",
                    reactor_status
                )

                last_reported_status = reactor_status

            update_temperature_rate(elapsed)

            temperature = self.temperature()

            if (
                temperature >= EMERGENCY_TEMPERATURE
                or reactor_status == "overheated"
            ):
                overheat_recovery_pending = True

                set_heat(
                    0.0,
                    "emergency protection"
                )

                handle_overheat()

            elif overheat_recovery_pending:
                set_heat(
                    0.0,
                    "emergency recovery latch"
                )

                handle_overheat()

                restart_after_overheat(
                    water_ready,
                    fuel_ready
                )

            elif (
                reactor_status == "no_coolant"
                or not water_ready
            ):
                set_heat(
                    0.0,
                    "coolant unavailable"
                )

                set_status(
                    "Waiting for cooling water",
                    "warn"
                )

            elif (
                reactor_status == "no_fuel"
                or not fuel_ready
            ):
                set_heat(
                    0.0,
                    "fuel unavailable"
                )

                set_status(
                    "Waiting for fuel rods",
                    "warn"
                )

            else:
                update_coefficient()

                control_elapsed += elapsed

                if control_elapsed >= CONTROL_INTERVAL:
                    control_heating()
                    control_elapsed = 0.0

                if (
                    transition_recalibration_active
                    or transition_model_refresh_pending
                ):
                    set_status(
                        "Reactor 12-hour thermal recalibration"
                    )

                elif target_heat is None:
                    set_status(
                        "Reactor stable target HEAT calibration"
                    )

                elif temperature_coefficient is None:
                    set_status(
                        "Reactor bootstrap temperature control"
                    )

                else:
                    set_status(
                        "Reactor temperature fine control"
                    )

        except Exception as error:
            print(
                "REACTOR CONTROL ERROR:",
                str(error)
            )

            set_status(
                "Reactor control error: " + str(error),
                "error"
            )

            set_heat(
                0.0,
                "control error protection"
            )

        sleep(POLL_INTERVAL)


run()