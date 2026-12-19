#!/usr/bin/env python3
from opendbc.car import get_safety_config, structs
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.interfaces import CarInterfaceBase
from opendbc.car.mazda.carcontroller import CarController
from opendbc.car.mazda.carstate import CarState
from opendbc.car.mazda.radar_interface import RadarInterface
from opendbc.car.mazda.values import CAR, LKAS_LIMITS, CarControllerParams, MazdaFlags, MazdaSafetyFlags, eps_envelope, \
  steer_to_zero_eps


class CarInterface(CarInterfaceBase):
  CarState = CarState
  CarController = CarController
  # The SCBS lidar as a short-range track on MAZDA_3_2014, only once a setting clears radarUnavailable
  RadarInterface = RadarInterface

  @staticmethod
  def configure_eps_torque_tune(candidate, tune):
    # params.toml's tunes are fitted on the 800-count scale; the measured envelope commands on 1200
    CarInterfaceBase.configure_torque_tune(candidate, tune)
    tune.torque.latAccelFactor *= CarControllerParams.TUNE_SCALE
    tune.torque.friction /= CarControllerParams.TUNE_SCALE

  @staticmethod
  def _get_params(ret: structs.CarParams, candidate, fingerprint, car_fw, alpha_long, is_release, docs) -> structs.CarParams:
    ret.brand = "mazda"
    ret.safetyConfigs = [get_safety_config(structs.CarParams.SafetyModel.mazda)]
    ret.radarUnavailable = True
    ret.deprecated.enableBsm = True

    # Older EPS firmware locks out at low speed, which is why those platforms are dashcam only. If we read a
    # steer-to-zero EPS at startup, the lockout and speed floor go away on any platform (like the 2022 CX-5 EPS in my
    # 2014 Mazda3, or in a 2017 CX-5). Older firmware keeps both, and if the EPS can't be read we go by the platform.
    steer_to_zero = steer_to_zero_eps(candidate, car_fw)
    ret.dashcamOnly = candidate not in (CAR.MAZDA_CX5, CAR.MAZDA_CX5_2022, CAR.MAZDA_CX9_2021) and not steer_to_zero

    ret.steerActuatorDelay = 0.1
    ret.steerLimitTimer = 0.8

    if eps_envelope(candidate, car_fw):
      # The steer-to-zero EPS's measured envelope, enforced by the panda as well
      ret.flags |= MazdaFlags.STEER_TO_ZERO_EPS.value
      ret.safetyConfigs[0].safetyParam |= MazdaSafetyFlags.EPS_HW.value
      # Command-to-torque lag measured on this EPS; lagd learns the rest
      ret.steerActuatorDelay = 0.14
      CarInterface.configure_eps_torque_tune(candidate, ret.lateralTuning)
    else:
      CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)

    # The low-speed profile still uses the EPS LKAS_BLOCK signal in CarState.
    if not steer_to_zero:
      ret.minSteerSpeed = LKAS_LIMITS.DISABLE_SPEED * CV.KPH_TO_MS

    ret.centerToFront = ret.wheelbase * 0.41

    return ret
