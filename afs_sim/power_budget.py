"""Optical power, photon-noise, and AFE gain budget for AFS component selection."""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

from .model import AFSParameters
from .sensitivity import sensitivity_chain


@dataclass(frozen=True)
class PowerBudgetParameters:
    primary_led_power_mw: float = 479.0  # OSRAM GC VJLPL1.13 typ. radiant flux @350 mA
    boosted_led_power_mw: float = 790.0  # engineering estimate near 700 mA from relative-flux curve
    pulse_width_us: float = 10.0
    minimum_wafer_reflectivity: float = 0.05
    pd_responsivity_a_per_w: float = 0.30  # conservative Si PIN value near 490 nm; verify lot
    adc_full_scale_v: float = 3.3  # assumption; verify ADC/AFE
    adc_bits: int = 16  # assumption
    target_normal_counts: float = 21_000.0
    photon_noise_allocation_nm_rms: float = 4.0

    # Conservative first-pass intensity efficiencies.
    led_collection: float = 0.25
    source_lenses_prism_mirrors: float = 0.75
    projection_grid: float = 0.50
    relay_beamsplitter_injection: float = 0.50
    forward_relay: float = 0.72
    af_beamsplitter_injection: float = 0.50
    objective_forward: float = 0.85
    objective_return: float = 0.85
    af_beamsplitter_return: float = 0.50
    return_relay: float = 0.72
    relay_beamsplitter_extraction: float = 0.50
    return_cube_branch: float = 0.50
    focus_analyzer_at_focus: float = 0.50
    return_lens_and_pd_fill: float = 0.80

    def to_dict(self) -> dict[str, float | int]:
        return asdict(self)


def _cascade(p: PowerBudgetParameters, led_power_w: float) -> dict[str, float]:
    forward_efficiency = float(
        np.prod(
            [
                p.led_collection,
                p.source_lenses_prism_mirrors,
                p.projection_grid,
                p.relay_beamsplitter_injection,
                p.forward_relay,
                p.af_beamsplitter_injection,
                p.objective_forward,
            ]
        )
    )
    wafer_incident_w = led_power_w * forward_efficiency
    wafer_reflected_w = wafer_incident_w * p.minimum_wafer_reflectivity
    common_return_efficiency = float(
        np.prod(
            [
                p.objective_return,
                p.af_beamsplitter_return,
                p.return_relay,
                p.relay_beamsplitter_extraction,
                p.return_cube_branch,
                p.return_lens_and_pd_fill,
            ]
        )
    )
    normal_pd_w = wafer_reflected_w * common_return_efficiency
    focus_pd_w = normal_pd_w * p.focus_analyzer_at_focus
    pulse_s = p.pulse_width_us * 1e-6
    return {
        "led_power_w": led_power_w,
        "forward_efficiency": forward_efficiency,
        "wafer_incident_w": wafer_incident_w,
        "wafer_reflected_w": wafer_reflected_w,
        "normal_pd_w": normal_pd_w,
        "focus_pd_w": focus_pd_w,
        "led_pulse_energy_j": led_power_w * pulse_s,
        "wafer_pulse_energy_j": wafer_incident_w * pulse_s,
        "normal_pd_pulse_energy_j": normal_pd_w * pulse_s,
        "focus_pd_pulse_energy_j": focus_pd_w * pulse_s,
        "total_normal_efficiency_from_led": normal_pd_w / led_power_w,
        "total_focus_efficiency_from_led": focus_pd_w / led_power_w,
    }


def power_and_gain_budget(
    afs: AFSParameters,
    power: PowerBudgetParameters | None = None,
) -> dict[str, object]:
    p = power or PowerBudgetParameters()
    primary = _cascade(p, p.primary_led_power_mw * 1e-3)
    boosted = _cascade(p, p.boosted_led_power_mw * 1e-3)
    chain = sensitivity_chain(afs)
    q_e = 1.602176634e-19
    target_voltage = (
        p.target_normal_counts / (2**p.adc_bits - 1) * p.adc_full_scale_v
    )

    def source_metrics(cascade: dict[str, float]) -> dict[str, float]:
        normal_current = cascade["normal_pd_w"] * p.pd_responsivity_a_per_w
        focus_current = cascade["focus_pd_w"] * p.pd_responsivity_a_per_w
        normal_electrons = (
            cascade["normal_pd_pulse_energy_j"] * p.pd_responsivity_a_per_w / q_e
        )
        shot_nsc_rms = np.sqrt(1.5 / normal_electrons)
        shot_z_nm_rms = shot_nsc_rms / float(chain["nsc_slope_per_um"]) * 1000.0
        return {
            **cascade,
            "normal_pd_current_a": normal_current,
            "focus_pd_current_a": focus_current,
            "normal_photoelectrons_per_pulse": normal_electrons,
            "shot_noise_nsc_rms": float(shot_nsc_rms),
            "shot_noise_equivalent_z_nm_rms": float(shot_z_nm_rms),
            "required_total_transimpedance_v_per_a": target_voltage / normal_current,
        }

    primary_metrics = source_metrics(primary)
    boosted_metrics = source_metrics(boosted)

    z_alloc_um = p.photon_noise_allocation_nm_rms * 1e-3
    required_normal_electrons = 1.5 / (
        float(chain["nsc_slope_per_um"]) * z_alloc_um
    ) ** 2
    required_normal_energy_j = required_normal_electrons * q_e / p.pd_responsivity_a_per_w
    required_led_energy_j = (
        required_normal_energy_j / primary["total_normal_efficiency_from_led"]
    )
    required_led_power_w = required_led_energy_j / (p.pulse_width_us * 1e-6)
    primary_margin_db = 10.0 * np.log10(
        primary["led_power_w"] / required_led_power_w
    )
    boosted_margin_db = 10.0 * np.log10(
        boosted["led_power_w"] / required_led_power_w
    )

    required_counts_rms = float(chain["required_combined_noise_per_input_counts_rms"])
    adc_lsb_v = p.adc_full_scale_v / (2**p.adc_bits - 1)
    allowed_adc_input_noise_v_rms = required_counts_rms * adc_lsb_v
    total_gain = primary_metrics["required_total_transimpedance_v_per_a"]
    allowed_pd_input_current_noise_a_rms = allowed_adc_input_noise_v_rms / total_gain
    integration_enbw_hz = 1.0 / (2.0 * p.pulse_width_us * 1e-6)
    allowed_pd_input_current_noise_a_per_rt_hz = (
        allowed_pd_input_current_noise_a_rms / np.sqrt(integration_enbw_hz)
    )

    return {
        "assumptions": p.to_dict(),
        "selected_350mA_LED": primary_metrics,
        "boosted_700mA_LED": boosted_metrics,
        "requirements": {
            "required_normal_photoelectrons_for_4nm_rms": required_normal_electrons,
            "required_normal_pd_energy_pj": required_normal_energy_j * 1e12,
            "required_led_pulse_energy_uj": required_led_energy_j * 1e6,
            "required_led_peak_power_mw": required_led_power_w * 1e3,
            "recommended_led_peak_power_with_3dB_margin_mw": required_led_power_w * 2e3,
            "primary_LED_margin_db": float(primary_margin_db),
            "boosted_LED_margin_db": float(boosted_margin_db),
            "target_normal_adc_voltage_v": target_voltage,
            "reflectivity_AGC_or_gain_range": 1.0 / p.minimum_wafer_reflectivity,
            "allowed_adc_input_noise_uv_rms": allowed_adc_input_noise_v_rms * 1e6,
            "allowed_pd_input_current_noise_na_rms": allowed_pd_input_current_noise_a_rms * 1e9,
            "integration_enbw_hz": integration_enbw_hz,
            "allowed_input_current_noise_pa_per_rt_hz": allowed_pd_input_current_noise_a_per_rt_hz * 1e12,
        },
    }
