"""ZoomPilot steering controller (by Zeph Leggett) for Mazdas on the steer-to-zero EPS envelope.

The control law is upstream's torque controller with its own gains; what differs is the torque
parameters: torqued's speed-binned learner supplies latAccelFactor and friction for the current speed
(selfdrive/locationd/speed_bin_learner.py), and controlsd keeps every FLM stage off while this runs.
"""


class MazdaSpeedBinTorquePolicy:
  # upstream's KP table, not the StarPilot fixed gain
  upstream_gains = True
  turn_assist = False

  def __init__(self, parent, cp):
    self.parent = parent

  def update(self, active, cs, vm, params, safety_limited, curvature, curvature_limited, delay):
    return self.parent.update_standard(active, cs, vm, params, safety_limited, curvature, curvature_limited, delay)
