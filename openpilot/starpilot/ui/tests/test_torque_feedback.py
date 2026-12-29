"""Direction-preserving steering demand, output identity and unavailable sources."""

from copy import deepcopy
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from opendbc.car.honda.values import HondaFlags
from opendbc.car.mazda.values import MazdaFlags
from openpilot.starpilot.ui.torque_feedback import observe_torque_feedback


DEFAULT_CP = NS(brand="test", maxLateralAccel=3.0)


class Messages(dict):
  def __init__(self, state="torqueState"):
    super().__init__({
      "carState": NS(canValid=True, canTimeout=False, vEgo=10.0),
      "carControl": NS(latActive=True, actuators=NS(torque=-0.9)),
      "controlsState": NS(lateralControlState=NS(which=lambda: state), curvature=0.002, desiredCurvature=0.004),
      "carOutput": NS(actuatorsOutput=NS(torque=0.25, torqueOutputCan=750)),
      "vehicleParameters": NS(valid=True, roll=0.01),
    })


def observe(sm, cp=DEFAULT_CP):
  return observe_torque_feedback(sm.get("carState"), sm.get("carControl"), sm.get("controlsState"),
                                 sm.get("carOutput"), sm.get("vehicleParameters"), cp)


class TorqueFeedbackTests(unittest.TestCase):
  def test_actual_normalized_output_not_request_or_raw_can(self):
    sm = Messages()
    self.assertEqual((observe(sm).utilization, observe(sm).source), (-0.25, "actuator_output"))
    sm["carControl"].actuators.torque = 0.95
    self.assertEqual(observe(sm).utilization, -0.25)
    sm["carOutput"].actuatorsOutput.torque = -0.7
    self.assertEqual(observe(sm).utilization, 0.7)
    sm["carOutput"].actuatorsOutput.torque = 0
    zero = observe(sm)
    self.assertEqual((zero.utilization, zero.source, zero.reason), (0, "actuator_output", "observed"))
    del sm["carOutput"]
    self.assertIsNone(observe(sm).utilization)

  def test_steer_to_zero_mazda_fills_the_bar_at_what_its_eps_delivers(self):
    sm = Messages()
    eps, stock = NS(brand="mazda", flags=int(MazdaFlags.STEER_TO_ZERO_EPS)), NS(brand="mazda", flags=0)
    for speed, delivered in ((5.0, 0.931), (12.5, 0.674), (30.0, 0.5184)):
      with self.subTest(speed=speed):
        sm["carState"].vEgo = speed
        sm["carOutput"].actuatorsOutput.torque = delivered
        self.assertAlmostEqual(observe(sm, eps).utilization, -1.0, places=2)
        sm["carOutput"].actuatorsOutput.torque = -delivered / 2
        self.assertAlmostEqual(observe(sm, eps).utilization, 0.5, places=2)
        self.assertEqual(observe(sm, stock).utilization, delivered / 2)
    sm["carOutput"].actuatorsOutput.torque = -0.9
    self.assertEqual(observe(sm, eps).utilization, 1.0)

  def test_mazda_angle_eps_shows_the_torque_it_delivers(self):
    flags = MazdaFlags.STEER_TO_ZERO_EPS | MazdaFlags.ANGLE_EPS
    v52, v6 = NS(brand="mazda", flags=int(flags)), NS(brand="mazda", flags=int(flags | MazdaFlags.ANGLE_EPS_V6))
    # 0x241 at its limit on the driveway (1240 counts), at 40 km/h, and at road speed
    for speed, delivered in ((2.5, 1240 / 1200), (40 / 3.6, 0.829), (14.0, 0.5184), (30.0, 0.5184)):
      for side in (-1, 1):
        with self.subTest(speed=speed, side=side):
          sm = Messages("angleState")
          sm["carState"].vEgo = speed
          sm["controlsState"].desiredCurvature = 0.0  # a straight plan: the bar is the EPS's work, not the plan
          sm["carOutput"].actuatorsOutput.torque = side * delivered
          result = observe(sm, v52)
          self.assertAlmostEqual(result.utilization, -side, places=2)
          self.assertEqual((result.source, result.reason), ("actuator_output", "observed"))
          sm["carOutput"].actuatorsOutput.torque = side * delivered / 2
          self.assertAlmostEqual(observe(sm, v52).utilization, -side / 2, places=2)
    sm["carState"].vEgo = 14.0
    sm["carOutput"].actuatorsOutput.torque = 0.5184
    self.assertGreater(observe(sm, v6).utilization, -0.8)  # V6 can do more there
    sm["carOutput"].actuatorsOutput.torque = float("nan")
    self.assertIsNone(observe(sm, v52).utilization)

  def test_mici_bar_shows_the_torque_the_angle_eps_delivers(self):
    from openpilot.selfdrive.ui.mici.onroad import torque_bar
    flags = int(MazdaFlags.STEER_TO_ZERO_EPS | MazdaFlags.ANGLE_EPS)
    sm = Messages("angleState")
    sm["carState"].vEgo = 30.0
    sm["carOutput"].actuatorsOutput.torque = 0.5184
    for cp, expected in ((NS(brand="mazda", flags=flags), -1.0), (NS(brand="tesla", flags=0, maxLateralAccel=6.0), 0.5)):
      with self.subTest(brand=cp.brand), patch.object(torque_bar, "ui_state", NS(sm=sm, CP=cp)):
        sm["controlsState"].desiredCurvature, sm["vehicleParameters"].roll = 3.0 / 900, 0.0
        bar = torque_bar.TorqueBar()
        for _ in range(300):
          bar._update_state()
        self.assertAlmostEqual(bar._torque_filter.x, expected, places=2)

  def test_angle_demand_uses_configured_scale_without_roll_bias(self):
    cases = ((0, 0.0), (5, 0.1 / 3), (10, 0.4 / 3), (15, 0.9 / 3), (20, 1.6 / 3))
    sm = Messages("angleState")
    for speed, expected in cases:
      with self.subTest(speed=speed):
        sm["carState"].vEgo = speed
        result = observe(sm)
        self.assertAlmostEqual(result.utilization, expected)
        self.assertEqual(result.source, "lateral_acceleration_demand")
    sm["controlsState"].desiredCurvature = 0.05
    self.assertEqual(observe(sm).utilization, 1)
    sm["controlsState"].desiredCurvature = -0.05
    self.assertEqual(observe(sm).utilization, -1)
    sm["carControl"].latActive = False
    self.assertEqual((observe(sm).utilization, observe(sm).reason), (0, "lateral_inactive"))

  def test_angle_and_curvature_demand_preserve_direction_on_banked_roads(self):
    for state in ("angleState", "curvatureState"):
      for roll in (-0.15, -0.08, 0, 0.08, 0.15):
        for direction in (-1, 1):
          with self.subTest(state=state, roll=roll, direction=direction):
            sm = Messages(state)
            sm["vehicleParameters"].roll = roll
            sm["controlsState"].desiredCurvature = direction * 0.001
            sm["controlsState"].curvature = -direction * 0.002
            sm["carOutput"].actuatorsOutput.torque = -direction
            result = observe(sm, NS(maxLateralAccel=1.5))
            self.assertAlmostEqual(result.utilization, direction * .1 / 1.5)
            self.assertEqual(result.source, "lateral_acceleration_demand")

  def test_estimate_is_not_measured_torque_and_cp_fallback_is_explicit(self):
    sm = Messages("angleState")
    sm["carOutput"].actuatorsOutput.torque = -1
    self.assertAlmostEqual(observe(sm, None).utilization, 0.4 / 3)
    self.assertAlmostEqual(observe(sm, NS(maxLateralAccel=2)).utilization, 0.4 / 2)
    for maximum in (0, -1, float("nan"), float("inf"), True, None):
      self.assertIsNone(observe(sm, NS(maxLateralAccel=maximum)).utilization)
    self.assertIsNone(observe(sm, NS()).utilization)

  def test_absent_or_disqualified_sources_are_not_default_messages(self):
    for state, services in (("torqueState", ("carState", "controlsState", "carOutput")),
                            ("angleState", ("carState", "controlsState", "carControl", "vehicleParameters"))):
      for service in services:
        with self.subTest(state=state, service=service):
          sm = Messages(state)
          sm[service] = None
          self.assertIsNone(observe(sm).utilization)
    self.assertIsNone(observe({}).utilization)

  def test_invalid_payload_is_unavailable_not_zero(self):
    for changes in ({"canValid": False}, {"canTimeout": True}):
      sm = Messages()
      vars(sm["carState"]).update(changes)
      self.assertIsNone(observe(sm).utilization)
    for torque in (float("nan"), float("inf"), -1.001, 1.001, True, None):
      sm = Messages()
      sm["carOutput"].actuatorsOutput.torque = torque
      self.assertIsNone(observe(sm).utilization)
    for service, field, value in (("vehicleParameters", "valid", False), ("vehicleParameters", "roll", float("nan")),
                                  ("carState", "vEgo", -1), ("carState", "vEgo", 1e308),
                                  ("controlsState", "curvature", float("inf")),
                                  ("controlsState", "desiredCurvature", None)):
      sm = Messages("angleState")
      setattr(sm[service], field, value)
      self.assertIsNone(observe(sm).utilization)
    self.assertIsNone(observe(Messages("unknownState")).utilization)

  def test_reported_rivian_handoff_and_current_torque_only_schema(self):
    sm = Messages()
    cp = NS(brand="rivian", maxLateralAccel=3.0)
    self.assertEqual(observe(sm, cp).utilization, -0.25)
    output = sm["carOutput"].actuatorsOutput
    output.lateralControlMode = "angle"
    self.assertAlmostEqual(observe(sm, cp).utilization, 0.4 / 3)
    self.assertEqual(observe(sm, cp).source, "lateral_acceleration_demand")
    for mode in ("torque", "torqueRecovering", "inactive"):
      output.lateralControlMode = mode
      self.assertEqual(observe(sm, cp).source, "actuator_output")
    output.lateralControlMode = "angle"
    output.torque = 0
    self.assertEqual(observe(sm, cp).source, "lateral_acceleration_demand")
    self.assertEqual(observe(sm).source, "actuator_output", "other brands cannot inherit Rivian handoff semantics")
    sm["carOutput"] = None
    self.assertIsNone(observe(sm, cp).utilization)
    sm["carOutput"] = NS(actuatorsOutput=output)
    output.lateralControlMode = "newUnknownChannel"
    self.assertIsNone(observe(sm, cp).utilization)

  def test_accord_angle_loop_shows_angle_error_not_roll(self):
    sm = Messages("angleState")
    cp = NS(brand="honda", flags=HondaFlags.EPS_ANGLE_LOOP_FW.value, maxLateralAccel=3.5886)
    sm["carState"].steeringAngleDeg = 1.0
    sm["carState"].vEgo = sm["carState"].vEgoRaw = 26.9
    sm["carOutput"].actuatorsOutput.steeringAngleDeg = 1.0
    sm["vehicleParameters"].roll = 0.0326  # the device's standing +1.87 deg roll bias
    sm["controlsState"].curvature = sm["controlsState"].desiredCurvature = 0.0
    self.assertEqual((observe(sm, cp).utilization, observe(sm, cp).source), (0.0, "angle_error"))
    self.assertEqual(observe(sm, NS(brand="honda", flags=0, maxLateralAccel=3.5886)).source, "lateral_acceleration_demand",
                     "without the angle-loop flag the bar shows the lateral-acceleration demand")
    sm["carOutput"].actuatorsOutput.steeringAngleDeg = 1.0 + 6.1  # left of the wheel by half the 12.2 deg clip
    self.assertAlmostEqual(observe(sm, cp).utilization, -0.5)
    sm["carOutput"].actuatorsOutput.steeringAngleDeg = 1.0 - 50.0
    self.assertEqual(observe(sm, cp).utilization, 1.0)
    sm["carControl"].latActive = False
    self.assertEqual(observe(sm, cp).utilization, 0.0)
    sm["carControl"].latActive = True
    del sm["carOutput"]
    self.assertIsNone(observe(sm, cp).utilization)

  def test_read_only(self):
    sm = Messages("angleState")
    before = deepcopy(vars(sm)), repr(sm)
    observe(sm)
    self.assertEqual((vars(sm), repr(sm)), before)


if __name__ == "__main__":
  unittest.main()
