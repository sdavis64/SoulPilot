#pragma once
#include "rednose/helpers/ekf.h"
extern "C" {
void pose_update_4(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_10(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_13(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_14(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_err_fun(double *nom_x, double *delta_x, double *out_683819771694077586);
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_8871308068828925587);
void pose_H_mod_fun(double *state, double *out_3872726354692004086);
void pose_f_fun(double *state, double dt, double *out_3095622253462521052);
void pose_F_fun(double *state, double dt, double *out_4875431368101405895);
void pose_h_4(double *state, double *unused, double *out_5273774288094903391);
void pose_H_4(double *state, double *unused, double *out_4928238905029559811);
void pose_h_10(double *state, double *unused, double *out_5722479623584514527);
void pose_H_10(double *state, double *unused, double *out_8484575054245207600);
void pose_h_13(double *state, double *unused, double *out_6996661899889830256);
void pose_H_13(double *state, double *unused, double *out_1715965079697227010);
void pose_h_14(double *state, double *unused, double *out_6067444671017690854);
void pose_H_14(double *state, double *unused, double *out_8011027337324932107);
void pose_predict(double *in_x, double *in_P, double *in_Q, double dt);
}