"""First-order optical and servo model for the Puma/Carrera autofocus system.

The model follows the training material's two-channel parallax principle.  It is
not a prescription-level reproduction of the proprietary optical assembly.
Unknown mechanical distances and prescriptions are deliberately exposed as
engineering starting values in :class:`AFSParameters`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Iterable

import numpy as np
from scipy.ndimage import gaussian_filter1d, shift as subpixel_shift


@dataclass(frozen=True)
class AFSParameters:
    """Configurable inputs for the reduced AFS model.

    Values documented by the supplied training material are marked ``source``.
    Values marked ``assumption`` are replaceable engineering starting points.
    """

    wavelength_nm: float = 490.0  # selected OSRAM cyan LED design wavelength
    led_channels: int = 2  # source: overall module 6 / Lec4
    projection_grid_bars: int = 28  # source: source-alignment procedure
    grid_pitch_um: float = 40.0  # assumption: mask drawing unavailable
    grid_duty_cycle: float = 0.5  # source: 50% overlap at best focus
    analyzer_offset_bar_fraction: float = 0.5  # source: half a bar width
    parallax_angle_deg: float = 10.0  # assumption: objective prescription unavailable
    return_relay_magnification: float = 1.0  # assumption
    objective_na: float = 0.4  # user-supplied design input
    wafer_space_af_na: float = 0.4  # user-supplied design input
    objective_focal_length_mm: float = 30.0  # user-supplied design input
    af_pupil_coincident_with_objective: bool = True  # user-supplied design input
    no_vignetting_in_active_range: bool = True  # user-supplied design input
    design_linear_range_um: float = 20.0  # +/- value; user-supplied design input
    design_focus_accuracy_um: float = 0.03  # +/-30 nm; user-supplied design input
    source_lens_focal_length_mm: float = 60.0  # source: alignment procedure
    source_extended_lens_focal_length_mm: float = 90.0  # source
    return_lens_focal_length_mm: float = 60.0  # source
    focus_offset_lens_focal_length_mm: float = 200.0  # assumption from legacy name
    af_doublet_focal_length_mm: float = 100.0  # assumption
    normal_signal_counts: float = 21_000.0  # source: alignment target
    channel_a_relative_power: float = 1.00  # assumption
    channel_b_relative_power: float = 0.98  # assumption
    detector_background_counts: float = 180.0  # assumption
    detector_noise_sigma_counts: float = 12.0  # assumption
    optical_blur_sigma_um: float = 1.2  # assumption
    response_envelope_sigma_um: float = 45.0  # assumption: finite relay aperture
    servo_bandwidth_hz: float = 100.0  # user-supplied design input
    actuator_time_constant_ms: float = 0.6  # assumption
    actuator_velocity_limit_um_s: float = 8_000.0  # assumption
    random_seed: int = 3010

    @property
    def bar_width_um(self) -> float:
        return self.grid_pitch_um * self.grid_duty_cycle

    @property
    def analyzer_offset_um(self) -> float:
        return self.bar_width_um * self.analyzer_offset_bar_fraction

    @property
    def shift_per_defocus(self) -> float:
        """Analyzer-plane grid shift in um per um of wafer defocus."""

        theta = np.deg2rad(self.parallax_angle_deg)
        return 2.0 * np.tan(theta) * self.return_relay_magnification

    @property
    def objective_pupil_offset_mm(self) -> float:
        return self.objective_focal_length_mm * np.tan(
            np.deg2rad(self.parallax_angle_deg)
        )

    @property
    def objective_pupil_radius_mm(self) -> float:
        """Paraxial entrance-pupil radius, f*NA, for air-side starting work."""

        return self.objective_focal_length_mm * self.objective_na

    @property
    def objective_half_angle_deg(self) -> float:
        return float(np.rad2deg(np.arcsin(self.objective_na)))

    @property
    def chief_ray_normalized_pupil_radius(self) -> float:
        """Chief-ray pupil coordinate normalized by the objective NA."""

        return float(
            np.sin(np.deg2rad(self.parallax_angle_deg)) / self.objective_na
        )

    @property
    def nominal_first_peak_defocus_um(self) -> float:
        return self.analyzer_offset_um / self.shift_per_defocus

    @property
    def nominal_next_zero_defocus_um(self) -> float:
        return self.bar_width_um / self.shift_per_defocus

    def to_dict(self) -> dict[str, float | int]:
        data = asdict(self)
        data.update(
            {
                "bar_width_um_calculated": self.bar_width_um,
                "analyzer_offset_um_calculated": self.analyzer_offset_um,
                "shift_per_defocus_calculated": self.shift_per_defocus,
                "objective_pupil_offset_mm_calculated": self.objective_pupil_offset_mm,
                "objective_pupil_radius_mm_calculated": self.objective_pupil_radius_mm,
                "objective_half_angle_deg_calculated": self.objective_half_angle_deg,
                "chief_ray_normalized_pupil_radius_calculated": self.chief_ray_normalized_pupil_radius,
                "nominal_first_peak_defocus_um_calculated": self.nominal_first_peak_defocus_um,
                "nominal_next_zero_defocus_um_calculated": self.nominal_next_zero_defocus_um,
            }
        )
        return data


def _broadcast_input(value: float | Iterable[float], shape: tuple[int, ...]) -> np.ndarray:
    return np.broadcast_to(np.asarray(value, dtype=float), shape).copy()


class AFSModel:
    """Grid-overlap autofocus model with Normal-channel normalization."""

    def __init__(self, parameters: AFSParameters | None = None) -> None:
        self.p = parameters or AFSParameters()
        samples_per_pitch = 256
        count = self.p.projection_grid_bars * samples_per_pitch
        self._x_um = np.linspace(
            0.0,
            self.p.projection_grid_bars * self.p.grid_pitch_um,
            count,
            endpoint=False,
        )
        self._dx_um = self._x_um[1] - self._x_um[0]
        phase = np.mod(self._x_um, self.p.grid_pitch_um)
        projection = (phase < self.p.bar_width_um).astype(float)
        sigma_samples = self.p.optical_blur_sigma_um / self._dx_um
        self._projection = gaussian_filter1d(projection, sigma_samples, mode="wrap")
        analyzer_phase = np.mod(
            self._x_um - self.p.analyzer_offset_um, self.p.grid_pitch_um
        )
        self._analyzer = (analyzer_phase < self.p.bar_width_um).astype(float)

    def _focus_transmission(self, defocus_um: np.ndarray, sign: float) -> np.ndarray:
        out = np.empty_like(defocus_um, dtype=float)
        for index, z_um in np.ndenumerate(defocus_um):
            shift_um = sign * self.p.shift_per_defocus * z_um
            shifted = subpixel_shift(
                self._projection,
                shift=shift_um / self._dx_um,
                mode="wrap",
                order=1,
                prefilter=False,
            )
            raw = float(np.sum(shifted * self._analyzer) / np.sum(shifted))
            envelope = np.exp(-0.5 * (z_um / self.p.response_envelope_sigma_um) ** 2)
            out[index] = 0.5 + (raw - 0.5) * envelope
        return out

    def response(
        self,
        defocus_um: float | Iterable[float],
        reflectivity: float | Iterable[float] = 1.0,
        *,
        noisy: bool = False,
        background_corrected: bool = True,
        seed: int | None = None,
    ) -> dict[str, np.ndarray]:
        """Return Focus/Normal detector signals and normalized S-curve.

        Positive and negative defocus move the A/B grid images in opposite
        directions.  Reflectivity multiplies all four optical signals.  Dividing
        each Focus signal by its paired Normal signal removes that common factor.
        """

        z = np.atleast_1d(np.asarray(defocus_um, dtype=float))
        rho = _broadcast_input(reflectivity, z.shape)
        ta = self._focus_transmission(z, +1.0)
        tb = self._focus_transmission(z, -1.0)
        level = self.p.normal_signal_counts
        bg = self.p.detector_background_counts

        na = rho * level * self.p.channel_a_relative_power + bg
        nb = rho * level * self.p.channel_b_relative_power + bg
        fa = rho * level * self.p.channel_a_relative_power * ta + bg
        fb = rho * level * self.p.channel_b_relative_power * tb + bg

        if noisy:
            rng = np.random.default_rng(self.p.random_seed if seed is None else seed)
            sigma = self.p.detector_noise_sigma_counts
            na = na + rng.normal(0.0, sigma, z.shape)
            nb = nb + rng.normal(0.0, sigma, z.shape)
            fa = fa + rng.normal(0.0, sigma, z.shape)
            fb = fb + rng.normal(0.0, sigma, z.shape)

        if background_corrected:
            na_d = np.maximum(na - bg, 1.0)
            nb_d = np.maximum(nb - bg, 1.0)
            fa_d = fa - bg
            fb_d = fb - bg
        else:
            na_d, nb_d, fa_d, fb_d = na, nb, fa, fb

        nsc = fa_d / na_d - fb_d / nb_d
        raw_difference = fa - fb
        return {
            "defocus_um": z,
            "reflectivity": rho,
            "focus_a_counts": fa,
            "focus_b_counts": fb,
            "normal_a_counts": na,
            "normal_b_counts": nb,
            "focus_a_normalized": fa_d / na_d,
            "focus_b_normalized": fb_d / nb_d,
            "raw_focus_difference_counts": raw_difference,
            "nsc": nsc,
        }

    def nsc_slope_at_focus(self, half_window_um: float = 2.0) -> float:
        z = np.linspace(-half_window_um, half_window_um, 81)
        nsc = self.response(z)["nsc"]
        return float(np.polyfit(z, nsc, 1)[0])

    def simulate_closed_loop(
        self,
        *,
        duration_s: float = 0.35,
        sample_rate_hz: float = 5_000.0,
        noisy: bool = True,
    ) -> dict[str, np.ndarray | float]:
        """Simulate the reduced SMAC/Z-AMP/VCM height loop.

        The supplied material names a lead-lag servo but gives no controller
        coefficients.  This model therefore uses a bandwidth-limited velocity
        command and a first-order VCM lag.  It is intended to demonstrate the
        feedback principle and to provide a tunable baseline, not controller
        qualification.
        """

        dt = 1.0 / sample_rate_hz
        t = np.arange(0.0, duration_s, dt)
        wafer = (
            0.55 * np.sin(2.0 * np.pi * 4.0 * t)
            + 0.25 * np.sin(2.0 * np.pi * 23.0 * t + 0.4)
            + 0.45 * np.exp(-0.5 * ((t - 0.21) / 0.008) ** 2)
        )
        reflectivity = 0.75 + 0.22 * np.sin(2.0 * np.pi * 7.0 * t + 0.8)

        stage = np.zeros_like(t)
        measured_defocus = np.zeros_like(t)
        nsc_trace = np.zeros_like(t)
        velocity = 0.0
        slope = self.nsc_slope_at_focus()
        rng = np.random.default_rng(self.p.random_seed + 1)
        noise_nsc_sigma = (
            np.sqrt(2.0) * self.p.detector_noise_sigma_counts / self.p.normal_signal_counts
            if noisy
            else 0.0
        )
        bandwidth_rad_s = 2.0 * np.pi * self.p.servo_bandwidth_hz
        tau_s = self.p.actuator_time_constant_ms * 1e-3

        for i in range(1, len(t)):
            physical_defocus = wafer[i - 1] - stage[i - 1]
            nsc = float(self.response([physical_defocus])["nsc"][0])
            nsc += rng.normal(0.0, noise_nsc_sigma)
            measured = nsc / slope
            velocity_demand = bandwidth_rad_s * measured
            velocity_demand = float(
                np.clip(
                    velocity_demand,
                    -self.p.actuator_velocity_limit_um_s,
                    self.p.actuator_velocity_limit_um_s,
                )
            )
            velocity += (velocity_demand - velocity) * min(dt / tau_s, 1.0)
            stage[i] = stage[i - 1] + velocity * dt
            measured_defocus[i] = measured
            nsc_trace[i] = nsc

        residual = wafer - stage
        return {
            "time_s": t,
            "wafer_height_um": wafer,
            "stage_height_um": stage,
            "residual_defocus_um": residual,
            "measured_defocus_um": measured_defocus,
            "nsc": nsc_trace,
            "open_loop_rms_um": float(np.sqrt(np.mean(wafer**2))),
            "closed_loop_rms_um": float(np.sqrt(np.mean(residual**2))),
            "nsc_slope_per_um": slope,
        }

    def overlap_patterns(self, defocus_um: float) -> dict[str, np.ndarray]:
        """Return one grid period for explanatory overlap plots."""

        mask = self._x_um < self.p.grid_pitch_um
        shift_samples = self.p.shift_per_defocus * defocus_um / self._dx_um
        a = subpixel_shift(
            self._projection, shift_samples, mode="wrap", order=1, prefilter=False
        )
        b = subpixel_shift(
            self._projection, -shift_samples, mode="wrap", order=1, prefilter=False
        )
        return {
            "x_um": self._x_um[mask],
            "projection_a": a[mask],
            "projection_b": b[mask],
            "analyzer": self._analyzer[mask],
        }

    def dynamic_focus_sweep(
        self,
        *,
        duration_s: float = 8.0,
        frames: int = 96,
        normal_energy_at_5pct_nj: float = 0.21024208125,
    ) -> dict[str, np.ndarray | float]:
        """Coupled focus/grid/energy sequence used by the animated result.

        The wafer moves inside the requested +/-20 um range while reflectivity
        and LED output also vary.  Focus and Normal energies are per 10 us
        pulse.  Normalization removes those common-mode power changes, leaving
        the parallax/grid-overlap focus signal.
        """

        t = np.linspace(0.0, duration_s, frames, endpoint=False)
        phase = 2.0 * np.pi * t / duration_s
        raw_z = 17.0 * np.sin(phase) + 3.0 * np.sin(2.0 * phase + 0.35)
        z_um = raw_z * (20.0 / np.max(np.abs(raw_z)))
        reflectivity = 0.10 + 0.05 * np.sin(0.72 * phase + 1.10)
        led_relative_power = 1.0 + 0.04 * np.sin(2.7 * phase + 0.25)
        common_scale = (reflectivity / 0.05) * led_relative_power

        response = self.response(z_um, reflectivity=1.0, noisy=False)
        ta = response["focus_a_normalized"]
        tb = response["focus_b_normalized"]
        normal_a_nj = normal_energy_at_5pct_nj * common_scale
        normal_b_nj = normal_a_nj * self.p.channel_b_relative_power
        focus_a_nj = normal_a_nj * ta
        focus_b_nj = normal_b_nj * tb
        normalized_nsc = focus_a_nj / normal_a_nj - focus_b_nj / normal_b_nj

        shift_a_um = self.p.shift_per_defocus * z_um
        shift_b_um = -shift_a_um
        return {
            "time_s": t,
            "wafer_defocus_um": z_um,
            "reflectivity": reflectivity,
            "led_relative_power": led_relative_power,
            "common_power_scale": common_scale,
            "grid_shift_a_um": shift_a_um,
            "grid_shift_b_um": shift_b_um,
            "focus_a_pulse_energy_nj": focus_a_nj,
            "focus_b_pulse_energy_nj": focus_b_nj,
            "normal_a_pulse_energy_nj": normal_a_nj,
            "normal_b_pulse_energy_nj": normal_b_nj,
            "focus_a_over_normal_a": focus_a_nj / normal_a_nj,
            "focus_b_over_normal_b": focus_b_nj / normal_b_nj,
            "nsc": normalized_nsc,
            "max_abs_defocus_um": float(np.max(np.abs(z_um))),
            "max_abs_single_grid_shift_um": float(np.max(np.abs(shift_a_um))),
            "max_a_b_grid_separation_um": float(np.max(np.abs(shift_a_um - shift_b_um))),
            "focus_energy_min_nj": float(min(np.min(focus_a_nj), np.min(focus_b_nj))),
            "focus_energy_max_nj": float(max(np.max(focus_a_nj), np.max(focus_b_nj))),
            "normal_energy_min_nj": float(min(np.min(normal_a_nj), np.min(normal_b_nj))),
            "normal_energy_max_nj": float(max(np.max(normal_a_nj), np.max(normal_b_nj))),
            "nsc_min": float(np.min(normalized_nsc)),
            "nsc_max": float(np.max(normalized_nsc)),
        }
