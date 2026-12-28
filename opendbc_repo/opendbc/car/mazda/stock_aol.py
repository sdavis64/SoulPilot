from opendbc.car import structs
from opendbc.car.mazda.values import CAR, MazdaFlags, MazdaSafetyFlags

CARS = frozenset((CAR.MAZDA_CX5, CAR.MAZDA_CX5_2022, CAR.MAZDA_CX9_2021))

# My 2014 Mazda3 with the 2022 CX-5 EPS. The retrofitted camera is faulted from the first frame of every drive and
# never sends a steering request, so the camera can't take the EPS back like it does on a CX-5. openpilot keeps
# sending the steering message the whole time instead, same as without AOL, and the panda only decides when torque
# is allowed (safety/modes/mazda.h). It only counts with the steer-to-zero EPS detected, and I pick the car by hand
# because a 2014 with this camera and EPS doesn't look like any one car, so a fixed fingerprint is fine here.
RELAY_CARS = frozenset((CAR.MAZDA_3_2014,))
RELAY_FLAGS = int(MazdaFlags.GEN1 | MazdaFlags.STEER_TO_ZERO_EPS)
# The same EPS with the angle firmware (angle.py). openpilot holds it in standby the whole time, so the camera is still
# out of it. V6 with "Steer by Angle" off never steers, so it isn't in here.
ANGLE_RELAY_FLAGS = frozenset((
  RELAY_FLAGS | int(MazdaFlags.ANGLE_EPS),
  RELAY_FLAGS | int(MazdaFlags.ANGLE_EPS | MazdaFlags.ANGLE_EPS_V6),
))


def safety_param(cp):
  """The Mazda safety param stock AOL runs with on this car, or None if it can't run AOL."""
  if cp.carFingerprint in CARS and int(cp.flags) == int(MazdaFlags.GEN1) and \
     cp.fingerprintSource != structs.CarParams.FingerprintSource.fixed:
    return 0
  if cp.carFingerprint in RELAY_CARS and int(cp.flags) == RELAY_FLAGS:
    return int(MazdaSafetyFlags.EPS_HW)
  if cp.carFingerprint in RELAY_CARS and int(cp.flags) in ANGLE_RELAY_FLAGS:
    return int(MazdaSafetyFlags.EPS_HW | MazdaSafetyFlags.ANGLE)
  return None


def qualified(cp, *, marked_only=False):
  param = safety_param(cp) if cp.brand == "mazda" else None
  return (param is not None and
          not cp.passive and not cp.notCar and not cp.dashcamOnly and
          cp.transmissionType != structs.CarParams.TransmissionType.manual and
          cp.pcmCruise and not cp.openpilotLongitudinalControl and len(cp.safetyConfigs) == 1 and
          cp.safetyConfigs[0].safetyModel == structs.CarParams.SafetyModel.mazda and
          cp.safetyConfigs[0].safetyParam == param and cp.alternativeExperience in ((32,) if marked_only else (0, 32)))


def temporary_restriction(cp, state):
  return bool(state is not None and qualified(cp, marked_only=True) and state.canValid and not state.canTimeout and
              not state.steerFaultPermanent and (state.gearShifter != structs.CarState.GearShifter.drive or
                                                 state.steerFaultTemporary or state.standstill or (cp.minSteerSpeed > 0 and state.vEgo < cp.minSteerSpeed)))


def native_observation(native, *, latched, panda_ready, restricted, now_ns, pending_since_ns):
  lost = not panda_ready or native is None
  if not latched or lost or restricted:
    return 0, lost, False
  if native.requestedLateral and native.lateralAllowed:
    return 0, False, False
  pending_since_ns = pending_since_ns or now_ns
  return pending_since_ns, False, now_ns - pending_since_ns >= 200_000_000
