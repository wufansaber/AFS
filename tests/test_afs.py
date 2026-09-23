import numpy as np

from afs_sim.model import AFSModel
from afs_sim.power_budget import power_and_gain_budget
from afs_sim.sensitivity import sensitivity_chain


def test_nsc_zero_and_odd_near_focus() -> None:
    model = AFSModel()
    z = np.array([-10.0, -2.0, 0.0, 2.0, 10.0])
    nsc = model.response(z)["nsc"]
    assert abs(nsc[2]) < 1e-10
    assert np.allclose(nsc[:2], -nsc[:2:-1], atol=1e-7)


def test_normalization_rejects_reflectivity_variation() -> None:
    model = AFSModel()
    z = np.linspace(-20.0, 20.0, 101)
    rho = np.linspace(0.3, 1.0, len(z))
    varying = model.response(z, reflectivity=rho)["nsc"]
    reference = model.response(z, reflectivity=1.0)["nsc"]
    assert np.max(np.abs(varying - reference)) < 1e-10


def test_closed_loop_reduces_focus_error() -> None:
    model = AFSModel()
    result = model.simulate_closed_loop(noisy=False)
    assert result["closed_loop_rms_um"] < 0.35 * result["open_loop_rms_um"]
    assert result["closed_loop_rms_um"] < 1.0


def test_analytical_sensitivity_matches_grid_simulation() -> None:
    model = AFSModel()
    analytical = sensitivity_chain(model.p)["nsc_slope_per_um"]
    simulated = model.nsc_slope_at_focus()
    assert np.isclose(analytical, simulated, rtol=0.01)


def test_design_range_and_adc_resolution_budget() -> None:
    model = AFSModel()
    chain = sensitivity_chain(model.p)
    assert chain["linear_range_inside_first_peak"]
    assert chain["ideal_adc_quantization_equivalent_nm_rms"] < 1.0


def test_primary_led_closes_photon_and_gain_budget() -> None:
    model = AFSModel()
    budget = power_and_gain_budget(model.p)
    primary = budget["selected_350mA_LED"]
    requirements = budget["requirements"]
    assert primary["shot_noise_equivalent_z_nm_rms"] < 4.0
    assert requirements["primary_LED_margin_db"] > 3.0
    assert 50e3 < primary["required_total_transimpedance_v_per_a"] < 1e6


def test_dynamic_focus_links_defocus_grid_and_energy() -> None:
    model = AFSModel()
    data = model.dynamic_focus_sweep(frames=48)
    assert np.max(np.abs(data["wafer_defocus_um"])) <= 20.0 + 1e-12
    assert np.allclose(data["grid_shift_a_um"], -data["grid_shift_b_um"])
    reconstructed = (
        data["focus_a_pulse_energy_nj"] / data["normal_a_pulse_energy_nj"]
        - data["focus_b_pulse_energy_nj"] / data["normal_b_pulse_energy_nj"]
    )
    assert np.allclose(data["nsc"], reconstructed)
    assert data["max_abs_single_grid_shift_um"] > 7.0


def test_grating_misalignment_swaps_a_b_transmission() -> None:
    model = AFSModel()
    response = model.response([-20.0, 0.0, 20.0])
    ta = response["focus_a_normalized"]
    tb = response["focus_b_normalized"]
    assert np.isclose(ta[1], 0.5, atol=1e-6)
    assert np.isclose(tb[1], 0.5, atol=1e-6)
    assert ta[0] < tb[0]
    assert ta[2] > tb[2]
    assert np.allclose(ta, tb[::-1], atol=1e-6)
