"""Sensitivity-chain calculations from wafer Z motion to ADC/NSC output."""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

from .model import AFSParameters


@dataclass(frozen=True)
class DetectionChainAssumptions:
    """Digital assumptions used until the PD/AFE hardware is measured."""

    adc_bits: int = 16
    adc_enob: float = 14.0
    accuracy_sigma_multiplier: float = 3.0

    def to_dict(self) -> dict[str, float | int]:
        return asdict(self)


def sensitivity_chain(
    p: AFSParameters,
    electronics: DetectionChainAssumptions | None = None,
) -> dict[str, float | int | bool]:
    """Calculate the small-signal optical/digital sensitivity chain.

    For a 50% duty grid at quadrature (half-bar-width offset):

    * analyzer shift: dx/dz = 2 M tan(theta)
    * one Focus channel: d(F/N)/dz = 4 M tan(theta) / pitch
    * differential NSC: dNSC/dz = 8 M tan(theta) / pitch
    * first peak: z_peak = pitch / (8 M tan(theta))
    """

    e = electronics or DetectionChainAssumptions()
    k_nsc = 8.0 * p.return_relay_magnification * np.tan(
        np.deg2rad(p.parallax_angle_deg)
    ) / p.grid_pitch_um
    k_channel = 0.5 * k_nsc
    accuracy_um = p.design_focus_accuracy_um
    normal_counts = p.normal_signal_counts
    adc_codes = 2**e.adc_bits - 1
    quantization_rms_counts = 1.0 / np.sqrt(12.0)
    enob_code_width_counts = 2.0 ** (e.adc_bits - e.adc_enob)
    enob_quantization_rms_counts = enob_code_width_counts / np.sqrt(12.0)
    normalization_noise_factor = np.sqrt(2.5)

    quantization_nsc_rms = normalization_noise_factor * quantization_rms_counts / normal_counts
    enob_nsc_rms = normalization_noise_factor * enob_quantization_rms_counts / normal_counts
    conservative_total_rms_um = accuracy_um / e.accuracy_sigma_multiplier

    # Conservative RSS allocation for +/-30 nm interpreted as a 3-sigma limit.
    budget_nm = {
        "optical_calibration_nm_rms": 4.0,
        "source_PD_speckle_nm_rms": 4.0,
        "analog_electronics_nm_rms": 3.0,
        "ADC_quantization_nm_rms": 1.0,
        "servo_dynamic_nm_rms": 6.0,
        "mechanical_thermal_nm_rms": 4.0,
    }
    budget_rss_nm = float(np.sqrt(np.sum(np.square(list(budget_nm.values())))))
    sensor_chain_allocation_nm = float(
        np.sqrt(
            budget_nm["source_PD_speckle_nm_rms"] ** 2
            + budget_nm["analog_electronics_nm_rms"] ** 2
            + budget_nm["ADC_quantization_nm_rms"] ** 2
        )
    )
    required_per_input_noise_counts = (
        sensor_chain_allocation_nm * 1e-3 * k_nsc * normal_counts
        / normalization_noise_factor
    )

    result: dict[str, float | int | bool] = {
        "adc_bits_assumption": e.adc_bits,
        "adc_enob_assumption": e.adc_enob,
        "adc_full_scale_codes": adc_codes,
        "normal_signal_counts": normal_counts,
        "normal_signal_fraction_of_adc_full_scale": normal_counts / adc_codes,
        "grid_shift_um_per_um_defocus": p.shift_per_defocus,
        "grid_shift_for_30nm_nm": p.shift_per_defocus * accuracy_um * 1000.0,
        "one_channel_normalized_slope_per_um": k_channel,
        "nsc_slope_per_um": k_nsc,
        "nsc_change_for_30nm": k_nsc * accuracy_um,
        "one_focus_channel_counts_change_for_30nm": normal_counts * k_channel * accuracy_um,
        "focus_AB_differential_counts_change_for_30nm": normal_counts * k_nsc * accuracy_um,
        "ideal_adc_quantization_equivalent_nm_rms": quantization_nsc_rms / k_nsc * 1000.0,
        "enob_quantization_equivalent_nm_rms": enob_nsc_rms / k_nsc * 1000.0,
        "conservative_total_accuracy_budget_nm_rms": conservative_total_rms_um * 1000.0,
        "proposed_budget_rss_nm_rms": budget_rss_nm,
        "proposed_sensor_chain_budget_nm_rms": sensor_chain_allocation_nm,
        "required_combined_noise_per_input_counts_rms": required_per_input_noise_counts,
        "design_linear_half_range_um": p.design_linear_range_um,
        "first_peak_half_range_um": p.nominal_first_peak_defocus_um,
        "linear_range_inside_first_peak": bool(
            p.design_linear_range_um < p.nominal_first_peak_defocus_um
        ),
    }
    result.update(budget_nm)
    return result

