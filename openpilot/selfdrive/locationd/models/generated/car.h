#pragma once
#include "rednose/helpers/ekf.h"
extern "C" {
void car_update_25(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_24(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_30(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_26(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_27(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_29(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_28(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_31(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_err_fun(double *nom_x, double *delta_x, double *out_8395059146786806354);
void car_inv_err_fun(double *nom_x, double *true_x, double *out_4489999819976656867);
void car_H_mod_fun(double *state, double *out_8337131445381918825);
void car_f_fun(double *state, double dt, double *out_7854934838664365151);
void car_F_fun(double *state, double dt, double *out_115041796886893941);
void car_h_25(double *state, double *unused, double *out_7695695907589008269);
void car_H_25(double *state, double *unused, double *out_5243113172589522317);
void car_h_24(double *state, double *unused, double *out_4454190129868703639);
void car_H_24(double *state, double *unused, double *out_7415762771595021883);
void car_h_30(double *state, double *unused, double *out_67569349231664172);
void car_H_30(double *state, double *unused, double *out_8675934570992421101);
void car_h_26(double *state, double *unused, double *out_2536835971577033479);
void car_H_26(double *state, double *unused, double *out_8984616491463578541);
void car_h_27(double *state, double *unused, double *out_4658909856144675584);
void car_H_27(double *state, double *unused, double *out_7547215431533187298);
void car_h_29(double *state, double *unused, double *out_4934103918429181473);
void car_H_29(double *state, double *unused, double *out_9186165915306813285);
void car_h_28(double *state, double *unused, double *out_7685314781831681642);
void car_H_28(double *state, double *unused, double *out_7296947886837412080);
void car_h_31(double *state, double *unused, double *out_3980212939770192411);
void car_H_31(double *state, double *unused, double *out_5212467210712561889);
void car_predict(double *in_x, double *in_P, double *in_Q, double dt);
void car_set_mass(double x);
void car_set_rotational_inertia(double x);
void car_set_center_to_front(double x);
void car_set_center_to_rear(double x);
void car_set_stiffness_front(double x);
void car_set_stiffness_rear(double x);
}