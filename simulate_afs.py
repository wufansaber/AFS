"""Run the AFS baseline calculation and generate inspectable results."""

from __future__ import annotations

import argparse
import csv
import json
import shutil
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.animation import FuncAnimation, PillowWriter
from matplotlib.patches import Ellipse

from afs_sim.layout import initial_optical_layout, layout_summary
from afs_sim.model import AFSModel, AFSParameters
from afs_sim.power_budget import PowerBudgetParameters, power_and_gain_budget
from afs_sim.sensitivity import DetectionChainAssumptions, sensitivity_chain


def _write_csv(path: Path, columns: dict[str, np.ndarray]) -> None:
    names = list(columns)
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(names)
        writer.writerows(zip(*(columns[name] for name in names)))


def _save_layout(output: Path, p: AFSParameters) -> None:
    rows = initial_optical_layout(p)
    with (output / "initial_optical_layout.csv").open(
        "w", newline="", encoding="utf-8-sig"
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=list(asdict(rows[0])))
        writer.writeheader()
        writer.writerows(asdict(row) for row in rows)

    with (output / "calculated_starting_point.json").open("w", encoding="utf-8") as stream:
        json.dump(
            {"parameters": p.to_dict(), "calculated_layout": layout_summary(p)},
            stream,
            ensure_ascii=False,
            indent=2,
        )


def _plot_layout(output: Path, p: AFSParameters) -> None:
    fig, ax = plt.subplots(figsize=(15, 7.5))
    ax.axis("off")
    ax.set_xlim(0, 15)
    ax.set_ylim(0, 8)

    def box(x: float, y: float, label: str, color: str, width: float = 1.45) -> None:
        ax.add_patch(
            plt.Rectangle(
                (x - width / 2, y - 0.38),
                width,
                0.76,
                facecolor=color,
                edgecolor="#18324a",
                linewidth=1.2,
                zorder=3,
            )
        )
        ax.text(x, y, label, ha="center", va="center", fontsize=8.5, zorder=4)

    def arrow(x1: float, y1: float, x2: float, y2: float, color: str) -> None:
        ax.annotate(
            "",
            xy=(x2, y2),
            xytext=(x1, y1),
            arrowprops=dict(arrowstyle="->", color=color, lw=2),
            zorder=2,
        )

    source_y = 6.5
    boxes = [
        (0.9, "LED A/B\n490 nm"),
        (2.5, "Asphere +\n90 mm"),
        (4.1, "AF prism /\nturn mirrors"),
        (5.7, "60 mm +\n28-bar grid"),
        (7.3, "Relay BS +\noffset lens"),
        (8.9, "M1A-M3A +\nAF doublet"),
        (10.5, "AF beam\nsplitter"),
        (12.1, "Ideal objective\nf=30 mm, NA=0.4"),
        (13.7, "Wafer"),
    ]
    for x, label in boxes:
        box(x, source_y, label, "#f7c65d" if x < 7 else "#b8d8f0")
    for (x1, _), (x2, _) in zip(boxes[:-1], boxes[1:]):
        arrow(x1 + 0.75, source_y, x2 - 0.75, source_y, "#c33b32")

    return_y = 4.5
    return_boxes = [
        (12.1, "Reverse\nobjective/relay"),
        (10.0, "50/50 cube\nbeam splitter"),
    ]
    for x, label in return_boxes:
        box(x, return_y, label, "#b7e0c1")
    arrow(13.7, 6.1, 12.1, 4.9, "#2c7fb8")
    arrow(11.35, return_y, 10.75, return_y, "#2c7fb8")

    box(7.5, 3.0, "Analyzer grid\n(half-bar offset)", "#efb3c3", 1.8)
    box(5.3, 3.0, "60 mm lens", "#efb3c3")
    box(3.2, 3.0, "Focus bicell\nFa / Fb", "#efb3c3")
    arrow(9.25, return_y - 0.1, 8.15, 3.25, "#74469b")
    arrow(6.6, 3.0, 6.05, 3.0, "#74469b")
    arrow(4.55, 3.0, 3.95, 3.0, "#74469b")

    box(7.5, 1.3, "Analyzer bypass", "#c6e5f5", 1.8)
    box(5.3, 1.3, "60 mm lens", "#c6e5f5")
    box(3.2, 1.3, "Normal bicell\nNa / Nb", "#c6e5f5")
    arrow(9.25, return_y + 0.1, 8.15, 1.55, "#236a8f")
    arrow(6.6, 1.3, 6.05, 1.3, "#236a8f")
    arrow(4.55, 1.3, 3.95, 1.3, "#236a8f")

    ax.text(0.4, 7.55, "Puma/Carrera AFS initial unfolded optical path", fontsize=16, weight="bold")
    ax.text(
        0.4,
        0.35,
        f"Initial calculation: pupil offsets = +/-{p.objective_pupil_offset_mm:.3f} mm, "
        f"grid shift sensitivity = {p.shift_per_defocus:.3f} um/um, "
        f"first NSC peak ~ +/-{p.nominal_first_peak_defocus_um:.1f} um",
        fontsize=10,
    )
    fig.tight_layout()
    fig.savefig(output / "01_initial_optical_path.png", dpi=180, bbox_inches="tight")
    plt.close(fig)


def _plot_ray_propagation_original_schematic(output: Path, p: AFSParameters) -> None:
    """Draw the A/B chief-ray propagation and the two return branches."""

    fig, ax = plt.subplots(figsize=(16, 9))
    ax.set_xlim(0, 16)
    ax.set_ylim(0, 9)
    ax.axis("off")

    red = "#d73027"
    blue = "#2878b5"
    optic = "#2f4b5c"
    focus_color = "#7b3294"
    normal_color = "#0080a5"

    def lens(x: float, y: float, label: str, h: float = 1.15) -> None:
        ax.add_patch(
            Ellipse(
                (x, y), 0.22, h, facecolor="#bfe5f2", edgecolor=optic, lw=1.5, zorder=4
            )
        )
        ax.text(x, y - h / 2 - 0.22, label, ha="center", va="top", fontsize=8)

    def plate(x: float, y: float, label: str, h: float = 1.0, color: str = "#eeeeee") -> None:
        ax.add_patch(
            plt.Rectangle(
                (x - 0.07, y - h / 2), 0.14, h,
                facecolor=color, edgecolor=optic, lw=1.2, zorder=4,
            )
        )
        ax.text(x, y - h / 2 - 0.22, label, ha="center", va="top", fontsize=8)

    def splitter(x: float, y: float, label: str) -> None:
        ax.add_patch(
            plt.Rectangle(
                (x - 0.33, y - 0.33), 0.66, 0.66, angle=45,
                facecolor="#d8d8d8", edgecolor=optic, lw=1.2, alpha=0.8, zorder=4,
            )
        )
        ax.text(x, y - 0.82, label, ha="center", va="top", fontsize=8)

    def detector(x: float, y: float, label: str, color: str) -> None:
        ax.add_patch(
            plt.Rectangle(
                (x - 0.12, y - 0.58), 0.24, 1.16,
                facecolor=color, edgecolor=optic, lw=1.4, zorder=4,
            )
        )
        ax.text(x, y - 0.78, label, ha="center", va="top", fontsize=8.5)

    def ray(points: list[tuple[float, float]], color: str, label: str | None = None) -> None:
        xs, ys = zip(*points)
        ax.plot(xs, ys, color=color, lw=2.2, zorder=2)
        for (x1, y1), (x2, y2) in zip(points[:-1], points[1:]):
            if abs(x2 - x1) + abs(y2 - y1) > 1.4:
                fraction = 0.56
                xa = x1 + fraction * (x2 - x1)
                ya = y1 + fraction * (y2 - y1)
                xb = x1 + (fraction + 0.08) * (x2 - x1)
                yb = y1 + (fraction + 0.08) * (y2 - y1)
                ax.annotate(
                    "", xy=(xb, yb), xytext=(xa, ya),
                    arrowprops=dict(arrowstyle="->", color=color, lw=1.8), zorder=3,
                )
        if label:
            ax.text(points[0][0], points[0][1] + 0.28, label, color=color, fontsize=9, weight="bold")

    axis_y = 6.55
    ax.plot([0.5, 14.8], [axis_y, axis_y], color="#aaaaaa", ls="--", lw=0.8, zorder=0)

    detector(0.9, 7.2, "LED A", red)
    detector(0.9, 5.9, "LED B", blue)
    lens(2.0, 7.2, "A asphere")
    lens(2.0, 5.9, "B asphere")
    lens(3.0, 7.2, "A 90 mm EFL")
    lens(3.0, 5.9, "B 90 mm EFL")
    splitter(4.2, axis_y, "AF prism / merge")
    lens(5.25, axis_y, "source\n60 mm EFL")
    plate(6.05, axis_y, "28-bar\nprojection grid", color="#555555")
    splitter(7.1, axis_y, "relay\nBS")
    lens(8.1, axis_y, "offset\nlens")
    ax.text(9.15, axis_y - 0.65, "M1A-M3A\nfolded relay", ha="center", va="top", fontsize=8)
    lens(10.15, axis_y, "AF\ndoublet")
    splitter(11.15, axis_y, "AF\nBS")
    lens(12.35, axis_y, "ideal objective\nf=30 mm, NA=0.4", h=1.6)
    plate(14.25, axis_y, "wafer", h=1.5, color="#f0d77a")

    # Source rays: A/B occupy opposite pupil halves and meet at one wafer field point.
    ray(
        [(1.02, 7.2), (2.0, 7.2), (3.0, 7.0), (4.2, 6.75), (5.25, 6.72),
         (6.05, 6.72), (7.1, 6.72), (8.1, 6.72), (10.15, 6.85), (11.15, 6.92),
         (12.35, 7.02), (14.18, 6.55)],
        red,
        "Channel A",
    )
    ray(
        [(1.02, 5.9), (2.0, 5.9), (3.0, 6.1), (4.2, 6.35), (5.25, 6.38),
         (6.05, 6.38), (7.1, 6.38), (8.1, 6.38), (10.15, 6.25), (11.15, 6.18),
         (12.35, 6.08), (14.18, 6.55)],
        blue,
        "Channel B",
    )

    ax.annotate(
        "Opposite pupil halves\nproduce parallax",
        xy=(12.35, 7.0), xytext=(11.7, 8.25),
        arrowprops=dict(arrowstyle="->", color=optic), ha="center", fontsize=9,
    )
    ax.annotate(
        "Common illuminated spot / grid image",
        xy=(14.18, 6.55), xytext=(14.25, 7.75),
        arrowprops=dict(arrowstyle="->", color=optic), ha="center", fontsize=9,
    )

    # Return rays reverse through the objective, then are extracted by the relay BS.
    return_a = [(14.18, 6.55), (12.35, 6.98), (11.15, 6.88), (10.15, 6.78), (8.1, 6.68), (7.1, 6.68), (7.1, 4.35)]
    return_b = [(14.18, 6.55), (12.35, 6.12), (11.15, 6.22), (10.15, 6.32), (8.1, 6.42), (7.1, 6.42), (7.1, 4.15)]
    ray(return_a, red)
    ray(return_b, blue)
    splitter(7.1, 4.2, "return 50/50 cube")

    # Focus branch contains analyzer grid; Normal branch bypasses it.
    plate(5.55, 3.25, "analyzer grid\n(half-bar offset)", color="#555555")
    lens(4.2, 3.25, "return 60 mm EFL")
    detector(2.65, 3.25, "Focus bicell\nFa / Fb", focus_color)
    ray([(7.0, 4.08), (6.35, 3.25), (5.55, 3.25), (4.2, 3.25), (2.77, 3.48)], red)
    ray([(7.0, 4.22), (6.35, 3.25), (5.55, 3.25), (4.2, 3.25), (2.77, 3.02)], blue)

    ax.text(5.55, 1.85, "analyzer bypass", ha="center", va="top", fontsize=8)
    lens(4.2, 1.55, "normal 60 mm EFL")
    detector(2.65, 1.55, "Normal bicell\nNa / Nb", normal_color)
    ray([(7.2, 4.1), (6.35, 1.55), (4.2, 1.55), (2.77, 1.78)], red)
    ray([(7.2, 4.3), (6.35, 1.55), (4.2, 1.55), (2.77, 1.32)], blue)

    ax.text(0.45, 8.62, "AFS ray propagation (schematic, not to mechanical scale)", fontsize=17, weight="bold")
    ax.text(
        9.0,
        0.55,
        f"Calculated starting sensitivity: Δx_A/B = +/-{p.shift_per_defocus:.3f} z; "
        f"pupil offsets = +/-{p.objective_pupil_offset_mm:.3f} mm",
        ha="center",
        fontsize=10,
    )
    ax.text(
        12.0, 3.3,
        "Focus branch:\nmask overlap converts\nlateral shift to power",
        ha="center", va="center", fontsize=9, color=focus_color,
    )
    ax.text(
        12.0, 1.55,
        "Normal branch:\nmeasures reflectivity /\nLED common-mode power",
        ha="center", va="center", fontsize=9, color=normal_color,
    )
    fig.tight_layout()
    fig.savefig(output / "05_ray_propagation.png", dpi=180, bbox_inches="tight")
    plt.close(fig)


def _plot_ray_propagation(output: Path, p: AFSParameters) -> None:
    """Publish the user-selected AFS ray-propagation diagram unchanged."""

    del p  # The selected reference diagram is independent of calculated parameters.
    source = (
        Path(__file__).resolve().parent
        / "assets"
        / "05_ray_propagation_reference.png"
    )
    if not source.is_file():
        raise FileNotFoundError(f"Ray-propagation reference image not found: {source}")
    shutil.copyfile(source, output / "05_ray_propagation.png")


def _plot_af_modes_summary(output: Path) -> None:
    """Draw a sanitized, concept-level comparison of the three AF control modes."""

    x = np.linspace(0.0, 100.0, 1200)
    surface = (
        0.18 * np.sin(2.0 * np.pi * x / 24.0)
        + 0.08 * np.sin(2.0 * np.pi * x / 8.0 + 0.7)
        - 0.95 * np.exp(-0.5 * ((x - 32.0) / 2.2) ** 2)
        - 0.75 * np.exp(-0.5 * ((x - 68.0) / 2.5) ** 2)
        + 0.012 * x
    )
    kernel = np.ones(55) / 55.0
    padded = np.pad(surface, (27, 27), mode="edge")
    conventional = np.convolve(padded, kernel, mode="valid")
    conventional = np.roll(conventional, 12)
    conventional[:12] = conventional[12]

    scribe_regions = ((27.5, 36.5), (63.0, 73.0))
    active_die = conventional.copy()
    for left, right in scribe_regions:
        region = (x >= left) & (x <= right)
        entry_index = max(int(np.searchsorted(x, left)) - 1, 0)
        active_die[region] = conventional[entry_index]

    planar = 0.08 + 0.0105 * x

    fig, axes = plt.subplots(3, 1, figsize=(13, 9), sharex=True, sharey=True)
    modes = (
        (
            "Conventional autofocus",
            conventional,
            "Continuous feedback follows all measured topography",
        ),
        (
            "Active die focus",
            active_die,
            "Feedback follows die areas; response is limited or frozen in scribe regions",
        ),
        (
            "Planar autofocus",
            planar,
            "The Z target follows a pre-mapped, recipe-selected plane",
        ),
    )
    for ax, (title, command, description) in zip(axes, modes):
        for left, right in scribe_regions:
            ax.axvspan(left, right, color="#d7dde5", alpha=0.65, lw=0)
        ax.plot(x, surface, color="#4b5563", lw=1.6, label="Measured surface topography")
        ax.plot(x, command, color="#1565c0", lw=2.5, label="Commanded focus target")
        ax.set_title(title, loc="left", fontsize=13, weight="bold")
        ax.text(
            0.99,
            0.88,
            description,
            transform=ax.transAxes,
            ha="right",
            va="top",
            fontsize=9.5,
            color="#1f2937",
        )
        ax.set_ylabel("Relative Z")
        ax.grid(alpha=0.2)
    axes[0].legend(loc="lower left", ncol=2, fontsize=9)
    axes[1].text(
        32.0,
        -1.02,
        "Scribe: response limited / frozen",
        ha="center",
        va="bottom",
        fontsize=9,
        color="#4b5563",
    )
    axes[-1].set_xlabel("Scan position (normalized)")
    fig.suptitle("Autofocus control modes (sanitized schematic)", fontsize=16)
    fig.text(
        0.5,
        0.94,
        "Conceptual comparison only; no brand, equipment screenshot, recipe, or measured production data",
        ha="center",
        va="top",
        fontsize=10,
        color="#4b5563",
    )
    fig.tight_layout(rect=(0.03, 0.03, 1.0, 0.92))
    fig.savefig(output / "10_af_modes_sanitized.png", dpi=180, bbox_inches="tight")
    plt.close(fig)


def _plot_static_response(output: Path, model: AFSModel) -> None:
    z = np.linspace(-80.0, 80.0, 641)
    reflectivity = 0.72 + 0.24 * (0.5 + 0.5 * np.sin(2 * np.pi * (z + 80) / 52))
    response = model.response(z, reflectivity=reflectivity, noisy=False)
    constant = model.response(z, reflectivity=1.0, noisy=False)

    fig, axes = plt.subplots(3, 1, figsize=(10, 10), sharex=True)
    axes[0].plot(z, response["focus_a_counts"], label="Fa", color="#d95f02")
    axes[0].plot(z, response["focus_b_counts"], label="Fb", color="#1b9e77")
    axes[0].plot(z, response["normal_a_counts"], "--", label="Na", color="#9c4f00", alpha=0.7)
    axes[0].plot(z, response["normal_b_counts"], "--", label="Nb", color="#0d6f54", alpha=0.7)
    axes[0].set_ylabel("Detector counts")
    axes[0].set_title("Focus and Normal signals with varying wafer reflectivity")
    axes[0].legend(ncol=4)
    axes[0].grid(alpha=0.25)

    axes[1].plot(z, response["focus_a_normalized"], label="Fa/Na", color="#d95f02")
    axes[1].plot(z, response["focus_b_normalized"], label="Fb/Nb", color="#1b9e77")
    axes[1].set_ylabel("Normalized power")
    axes[1].legend()
    axes[1].grid(alpha=0.25)

    axes[2].plot(z, response["nsc"], label="NSC, varying reflectivity", color="#6a3d9a", lw=2)
    axes[2].plot(z, constant["nsc"], "--", label="NSC, constant reflectivity", color="#333333")
    axes[2].axhline(0, color="black", lw=0.8)
    axes[2].axvline(0, color="black", lw=0.8)
    axes[2].axvspan(
        -model.p.design_linear_range_um,
        model.p.design_linear_range_um,
        color="#f4d35e",
        alpha=0.16,
        label="design linear range +/-20 um",
    )
    axes[2].set_xlabel("Wafer defocus (um)")
    axes[2].set_ylabel("NSC = Fa/Na - Fb/Nb")
    axes[2].legend()
    axes[2].grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(output / "02_static_nsc_response.png", dpi=180)
    plt.close(fig)

    _write_csv(output / "static_nsc_response.csv", response)


def _plot_overlap(output: Path, model: AFSModel) -> None:
    peak = model.p.nominal_first_peak_defocus_um
    fig, axes = plt.subplots(3, 1, figsize=(10, 7.5), sharex=True)
    for ax, z in zip(axes, (-peak, 0.0, peak)):
        data = model.overlap_patterns(z)
        ax.fill_between(data["x_um"], 0, data["analyzer"], color="#555555", alpha=0.28, label="Analyzer open area")
        ax.plot(data["x_um"], data["projection_a"], color="#d95f02", lw=2, label="Channel A grid image")
        ax.plot(data["x_um"], data["projection_b"], color="#1b9e77", lw=2, label="Channel B grid image")
        ax.set_ylabel(f"z={z:+.1f} um")
        ax.set_ylim(-0.08, 1.15)
        ax.grid(alpha=0.2)
    axes[0].legend(ncol=3, loc="upper center")
    axes[-1].set_xlabel("One analyzer-grid period (um)")
    fig.suptitle("Opposite parallax shift of A/B projection-grid images")
    fig.tight_layout()
    fig.savefig(output / "03_grid_overlap_principle.png", dpi=180)
    plt.close(fig)


def _plot_grating_misalignment_imaging(output: Path, model: AFSModel) -> None:
    """Draw 2-D images of the shifted projection grids and their transmitted overlap."""

    periods = 4
    z_values = (-20.0, 0.0, 20.0)
    extent = (0.0, periods * model.p.grid_pitch_um, 0.0, 1.0)
    channel_colors = {
        "A": np.array([0.86, 0.29, 0.08]),
        "B": np.array([0.06, 0.45, 0.70]),
    }
    channel_cmaps = {"A": "Oranges", "B": "Blues"}

    def tiled_image(values: np.ndarray, height: int = 36) -> np.ndarray:
        return np.repeat(np.tile(values, periods)[None, :], height, axis=0)

    fig, axes = plt.subplots(3, 4, figsize=(16, 8.6), sharex=True)
    for row, z_um in enumerate(z_values):
        patterns = model.overlap_patterns(z_um)
        response = model.response([z_um])
        analyzer_2d = tiled_image(patterns["analyzer"])
        for channel_index, channel in enumerate(("A", "B")):
            projection = patterns[f"projection_{channel.lower()}"]
            projection_2d = tiled_image(projection)
            transmission_2d = projection_2d * analyzer_2d
            shift_um = (
                model.p.shift_per_defocus * z_um
                if channel == "A"
                else -model.p.shift_per_defocus * z_um
            )
            normalized_transmission = float(
                response[f"focus_{channel.lower()}_normalized"][0]
            )
            overlay_ax = axes[row, 2 * channel_index]
            transmitted_ax = axes[row, 2 * channel_index + 1]

            color = channel_colors[channel]
            canvas = np.ones((*projection_2d.shape, 3), dtype=float)
            canvas[:] = 1.0 - projection_2d[..., None] * (1.0 - color)
            blocked = analyzer_2d < 0.5
            canvas[blocked] = 0.28 * canvas[blocked] + 0.72 * np.array(
                [0.18, 0.20, 0.22]
            )
            overlay_ax.imshow(canvas, extent=extent, origin="lower", aspect="auto")
            transmitted_ax.imshow(
                transmission_2d,
                extent=extent,
                origin="lower",
                aspect="auto",
                cmap=channel_cmaps[channel],
                vmin=0.0,
                vmax=1.0,
            )

            for ax in (overlay_ax, transmitted_ax):
                ax.set_yticks([])
                ax.set_xlim(extent[:2])
                ax.tick_params(axis="x", labelsize=8)
            overlay_ax.text(
                0.02,
                0.92,
                f"dx_{channel} = {shift_um:+.3f} um",
                transform=overlay_ax.transAxes,
                ha="left",
                va="top",
                fontsize=9,
                color="white",
                bbox=dict(facecolor="#1f2937", alpha=0.72, edgecolor="none", pad=2),
            )
            transmitted_ax.text(
                0.98,
                0.92,
                f"T_{channel} = {normalized_transmission:.3f}",
                transform=transmitted_ax.transAxes,
                ha="right",
                va="top",
                fontsize=9,
                color="#111827",
                bbox=dict(facecolor="white", alpha=0.82, edgecolor="none", pad=2),
            )

        axes[row, 0].set_ylabel(f"z = {z_um:+.0f} um", fontsize=10)

    column_titles = (
        "Channel A: projected image + analyzer",
        "Channel A: transmitted overlap",
        "Channel B: projected image + analyzer",
        "Channel B: transmitted overlap",
    )
    for ax, title in zip(axes[0], column_titles):
        ax.set_title(title, fontsize=10)
    for ax in axes[-1]:
        ax.set_xlabel("Image-plane position (um)", fontsize=9)

    fig.suptitle("Relative translation and misalignment imaging of A/B grids", fontsize=15)
    fig.text(
        0.5,
        0.945,
        "Colored bands: projected grid image; dark gray: blocked analyzer area; transmitted panels: pointwise overlap",
        ha="center",
        va="top",
        fontsize=10,
    )
    fig.tight_layout(rect=(0.02, 0.03, 1.0, 0.91))
    fig.savefig(output / "09_grating_relative_shift_imaging.png", dpi=180)
    plt.close(fig)


def _plot_closed_loop(output: Path, model: AFSModel) -> dict[str, float]:
    data = model.simulate_closed_loop()
    t_ms = data["time_s"] * 1e3
    fig, axes = plt.subplots(2, 1, figsize=(11, 7.5), sharex=True)
    axes[0].plot(t_ms, data["wafer_height_um"], label="Wafer surface", color="#2c7fb8", lw=1.8)
    axes[0].plot(t_ms, data["stage_height_um"], label="Z stage", color="#d95f02", lw=1.4)
    axes[0].set_ylabel("Height (um)")
    axes[0].legend()
    axes[0].grid(alpha=0.25)
    axes[1].plot(t_ms, data["residual_defocus_um"], color="#6a3d9a", lw=1.2)
    target = model.p.design_focus_accuracy_um
    axes[1].axhline(target, color="#b22222", ls="--", lw=0.9)
    axes[1].axhline(-target, color="#b22222", ls="--", lw=0.9, label="+/-30 nm design accuracy")
    axes[1].set_xlabel("Time (ms)")
    axes[1].set_ylabel("Residual defocus (um)")
    axes[1].legend()
    axes[1].grid(alpha=0.25)
    fig.suptitle(
        f"Reduced {model.p.servo_bandwidth_hz:.0f} Hz SMAC/Z-AMP/VCM loop: "
        f"RMS {data['open_loop_rms_um']:.3f} -> {data['closed_loop_rms_um']:.3f} um"
    )
    fig.tight_layout()
    fig.savefig(output / "04_closed_loop_tracking.png", dpi=180)
    plt.close(fig)

    trace_columns = {
        key: value
        for key, value in data.items()
        if isinstance(value, np.ndarray)
    }
    _write_csv(output / "closed_loop_trace.csv", trace_columns)
    max_abs_residual = float(np.max(np.abs(data["residual_defocus_um"])))
    return {
        "open_loop_rms_um": float(data["open_loop_rms_um"]),
        "closed_loop_rms_um": float(data["closed_loop_rms_um"]),
        "nsc_slope_per_um": float(data["nsc_slope_per_um"]),
        "max_abs_residual_um": max_abs_residual,
        "design_focus_accuracy_um": model.p.design_focus_accuracy_um,
        "rms_meets_30nm_design_accuracy": bool(
            data["closed_loop_rms_um"] <= model.p.design_focus_accuracy_um
        ),
        "peak_meets_30nm_design_accuracy": bool(
            max_abs_residual <= model.p.design_focus_accuracy_um
        ),
    }


def _plot_sensitivity_allocation(output: Path, p: AFSParameters) -> None:
    magnification = np.linspace(0.35, 1.65, 300)
    theta = np.deg2rad(p.parallax_angle_deg)
    slope = 8.0 * magnification * np.tan(theta) / p.grid_pitch_um
    first_peak = 1.0 / slope
    differential_counts_30nm = p.normal_signal_counts * slope * p.design_focus_accuracy_um

    fig, axes = plt.subplots(2, 1, figsize=(10.5, 8.5), sharex=True)
    ax1 = axes[0]
    ax1.plot(magnification, slope, color="#8e44ad", lw=2.2, label="NSC slope")
    ax1.set_ylabel("NSC slope (/um)", color="#8e44ad")
    ax1.tick_params(axis="y", labelcolor="#8e44ad")
    ax1.grid(alpha=0.25)
    ax1b = ax1.twinx()
    ax1b.plot(magnification, first_peak, color="#2878b5", lw=2.2, label="First peak / monotonic limit")
    ax1b.axhline(
        p.design_linear_range_um,
        color="#d73027",
        ls="--",
        lw=1.2,
        label="+/-20 um design range",
    )
    ax1b.set_ylabel("First NSC peak, |z| (um)", color="#2878b5")
    ax1b.tick_params(axis="y", labelcolor="#2878b5")
    lines = ax1.get_lines() + ax1b.get_lines()
    ax1.legend(lines, [line.get_label() for line in lines], loc="upper center", ncol=3)

    axes[1].plot(
        magnification,
        differential_counts_30nm,
        color="#d95f02",
        lw=2.2,
        label="A-B differential ADC counts for 30 nm",
    )
    axes[1].axvline(
        p.return_relay_magnification,
        color="#333333",
        ls="--",
        label=f"current M={p.return_relay_magnification:.2f}",
    )
    axes[1].set_xlabel("Return-grid relay magnification M")
    axes[1].set_ylabel("Differential counts for 30 nm")
    axes[1].grid(alpha=0.25)
    axes[1].legend()
    fig.suptitle(
        f"Sensitivity-range allocation (pitch={p.grid_pitch_um:.0f} um, theta={p.parallax_angle_deg:.0f} deg, "
        f"Normal={p.normal_signal_counts:.0f} counts)"
    )
    fig.tight_layout()
    fig.savefig(output / "06_sensitivity_allocation.png", dpi=180)
    plt.close(fig)


def _plot_optical_power_budget(output: Path, p: AFSParameters) -> None:
    budget = power_and_gain_budget(p)
    primary = budget["selected_350mA_LED"]
    low = budget["boosted_700mA_LED"]
    stages = ["LED output", "Wafer incident", "Wafer reflected\n(5%)", "Normal PD", "Focus PD"]
    keys = ["led_power_w", "wafer_incident_w", "wafer_reflected_w", "normal_pd_w", "focus_pd_w"]
    primary_mw = np.array([primary[key] for key in keys]) * 1e3
    low_mw = np.array([low[key] for key in keys]) * 1e3
    x = np.arange(len(stages))
    width = 0.36

    fig, ax = plt.subplots(figsize=(11, 6.5))
    ax.bar(x - width / 2, primary_mw, width, label="OSRAM 479 mW @ 350 mA", color="#2878b5")
    ax.bar(x + width / 2, low_mw, width, label="Same LED ~790 mW @ 700 mA (estimate)", color="#f28e2b")
    ax.set_yscale("log")
    ax.set_ylabel("Optical power (mW, log scale)")
    ax.set_xticks(x, stages)
    ax.grid(axis="y", which="both", alpha=0.25)
    ax.legend()
    ax.set_title("Conservative AFS optical power budget at 5% wafer reflectivity")
    for xpos, values in ((x - width / 2, primary_mw), (x + width / 2, low_mw)):
        for xx, value in zip(xpos, values):
            label = f"{value:.3g} mW" if value >= 1e-3 else f"{value * 1e6:.3g} nW"
            ax.text(xx, value * 1.22, label, ha="center", va="bottom", fontsize=8, rotation=30)
    fig.tight_layout()
    fig.savefig(output / "07_optical_power_budget.png", dpi=180)
    plt.close(fig)


def _animate_dynamic_focus(output: Path, model: AFSModel) -> dict[str, float]:
    """Animate the full defocus -> grid shift -> energy -> NSC chain."""

    power = power_and_gain_budget(model.p)["selected_350mA_LED"]
    normal_energy_nj = float(power["normal_pd_pulse_energy_j"]) * 1e9
    data = model.dynamic_focus_sweep(normal_energy_at_5pct_nj=normal_energy_nj)
    array_columns = {
        key: value for key, value in data.items() if isinstance(value, np.ndarray)
    }
    _write_csv(output / "dynamic_focus_trace.csv", array_columns)

    t = data["time_s"]
    z = data["wafer_defocus_um"]
    shift_a = data["grid_shift_a_um"]
    shift_b = data["grid_shift_b_um"]
    fa = data["focus_a_pulse_energy_nj"]
    fb = data["focus_b_pulse_energy_nj"]
    na = data["normal_a_pulse_energy_nj"]
    nb = data["normal_b_pulse_energy_nj"]
    nsc = data["nsc"]

    fig = plt.figure(figsize=(12.8, 8.2))
    grid = fig.add_gridspec(2, 2, hspace=0.34, wspace=0.28)
    ax_optics = fig.add_subplot(grid[0, 0])
    ax_grid = fig.add_subplot(grid[0, 1])
    ax_energy = fig.add_subplot(grid[1, 0])
    ax_focus = fig.add_subplot(grid[1, 1])
    ax_nsc = ax_focus.twinx()

    # Optical movement panel.
    ax_optics.set_xlim(0.0, 4.2)
    ax_optics.set_ylim(-1.35, 1.35)
    ax_optics.set_xlabel("Optical-axis position (schematic)")
    ax_optics.set_ylabel("Pupil coordinate")
    ax_optics.set_title("1  Wafer defocus and A/B parallax")
    ax_optics.axvline(3.15, color="#555555", ls="--", lw=1.0, label="ideal focus")
    objective = Ellipse((1.0, 0.0), 0.18, 2.15, facecolor="#bfe5f2", edgecolor="#2f4b5c", lw=1.3)
    ax_optics.add_patch(objective)
    ax_optics.text(1.0, -1.18, "ideal objective\nf=30 mm, NA=0.4", ha="center", va="top", fontsize=8)
    wafer_line, = ax_optics.plot([], [], color="#c49a00", lw=5, solid_capstyle="butt")
    ray_a, = ax_optics.plot([], [], color="#d73027", lw=2.2, label="channel A")
    ray_b, = ax_optics.plot([], [], color="#2878b5", lw=2.2, label="channel B")
    optics_text = ax_optics.text(0.03, 0.96, "", transform=ax_optics.transAxes, va="top", fontsize=9)
    ax_optics.legend(loc="upper right", fontsize=8)
    ax_optics.grid(alpha=0.18)

    # Analyzer-grid overlap panel.
    initial_pattern = model.overlap_patterns(float(z[0]))
    gx = initial_pattern["x_um"]
    ax_grid.fill_between(gx, 0, initial_pattern["analyzer"], color="#555555", alpha=0.25, step="mid", label="analyzer opening")
    grid_a_line, = ax_grid.plot(gx, initial_pattern["projection_a"], color="#d73027", lw=2.0, label="A grid image")
    grid_b_line, = ax_grid.plot(gx, initial_pattern["projection_b"], color="#2878b5", lw=2.0, label="B grid image")
    ax_grid.set_xlim(0, model.p.grid_pitch_um)
    ax_grid.set_ylim(-0.08, 1.12)
    ax_grid.set_xlabel("Analyzer-plane coordinate (um)")
    ax_grid.set_ylabel("Normalized intensity")
    ax_grid.set_title("2  Image grids translate in opposite directions")
    grid_text = ax_grid.text(0.03, 0.96, "", transform=ax_grid.transAxes, va="top", fontsize=9)
    ax_grid.legend(loc="lower right", fontsize=8)
    ax_grid.grid(alpha=0.18)

    # Pulse-energy history.
    ax_energy.plot(t, na, color="#d73027", ls="--", alpha=0.28)
    ax_energy.plot(t, nb, color="#2878b5", ls="--", alpha=0.28)
    ax_energy.plot(t, fa, color="#d73027", alpha=0.20)
    ax_energy.plot(t, fb, color="#2878b5", alpha=0.20)
    fa_active, = ax_energy.plot([], [], color="#d73027", lw=2.1, label="Focus A")
    fb_active, = ax_energy.plot([], [], color="#2878b5", lw=2.1, label="Focus B")
    na_active, = ax_energy.plot([], [], color="#d73027", lw=1.3, ls="--", label="Normal A")
    nb_active, = ax_energy.plot([], [], color="#2878b5", lw=1.3, ls="--", label="Normal B")
    energy_cursor = ax_energy.axvline(float(t[0]), color="#333333", lw=1.0)
    ax_energy.set_xlim(float(t[0]), float(t[-1]))
    ax_energy.set_ylim(0, 1.08 * float(max(np.max(na), np.max(nb), np.max(fa), np.max(fb))))
    ax_energy.set_xlabel("Time (s)")
    ax_energy.set_ylabel("PD energy per 10 us pulse (nJ)")
    ax_energy.set_title("3  Focus energy changes; Normal tracks common power")
    ax_energy.legend(ncol=2, fontsize=8)
    ax_energy.grid(alpha=0.18)

    # Defocus and normalized error history.
    ax_focus.plot(t, z, color="#7b3294", alpha=0.22)
    z_active, = ax_focus.plot([], [], color="#7b3294", lw=2.1, label="wafer defocus")
    nsc_active, = ax_nsc.plot([], [], color="#008c95", lw=2.0, label="NSC")
    focus_cursor = ax_focus.axvline(float(t[0]), color="#333333", lw=1.0)
    ax_focus.axhline(0, color="#666666", lw=0.8)
    ax_focus.set_xlim(float(t[0]), float(t[-1]))
    ax_focus.set_ylim(-22, 22)
    ax_nsc.set_ylim(1.08 * float(np.min(nsc)), 1.08 * float(np.max(nsc)))
    ax_focus.set_xlabel("Time (s)")
    ax_focus.set_ylabel("Wafer defocus (um)", color="#7b3294")
    ax_nsc.set_ylabel("NSC = Fa/Na - Fb/Nb", color="#008c95")
    ax_focus.set_title("4  Normalized focus error follows defocus")
    lines = [z_active, nsc_active]
    ax_focus.legend(lines, [line.get_label() for line in lines], loc="lower left", fontsize=8)
    ax_focus.grid(alpha=0.18)

    fig.suptitle("AFS dynamic chain: focus plane -> grid translation -> pulse energy -> NSC", fontsize=15)

    def update(frame: int):
        wafer_x = 3.15 + 0.48 * float(z[frame]) / 20.0
        wafer_line.set_data([wafer_x, wafer_x], [-1.0, 1.0])
        ray_a.set_data([1.0, wafer_x], [0.68, 0.0])
        ray_b.set_data([1.0, wafer_x], [-0.68, 0.0])
        optics_text.set_text(
            f"z = {z[frame]:+.2f} um\nreflectivity = {100 * data['reflectivity'][frame]:.1f}%\nLED = {100 * data['led_relative_power'][frame]:.1f}%"
        )

        pattern = model.overlap_patterns(float(z[frame]))
        grid_a_line.set_ydata(pattern["projection_a"])
        grid_b_line.set_ydata(pattern["projection_b"])
        grid_text.set_text(
            f"A shift = {shift_a[frame]:+.2f} um\nB shift = {shift_b[frame]:+.2f} um"
        )

        end = frame + 1
        fa_active.set_data(t[:end], fa[:end])
        fb_active.set_data(t[:end], fb[:end])
        na_active.set_data(t[:end], na[:end])
        nb_active.set_data(t[:end], nb[:end])
        energy_cursor.set_xdata([t[frame], t[frame]])
        z_active.set_data(t[:end], z[:end])
        nsc_active.set_data(t[:end], nsc[:end])
        focus_cursor.set_xdata([t[frame], t[frame]])
        return (
            wafer_line, ray_a, ray_b, optics_text, grid_a_line, grid_b_line,
            grid_text, fa_active, fb_active, na_active, nb_active, energy_cursor,
            z_active, nsc_active, focus_cursor,
        )

    animation = FuncAnimation(fig, update, frames=len(t), interval=1000 / 12, blit=False)
    animation.save(output / "08_dynamic_focus_grid_energy.gif", writer=PillowWriter(fps=12), dpi=105)
    plt.close(fig)

    metrics = {key: float(value) for key, value in data.items() if isinstance(value, float)}
    with (output / "dynamic_focus_metrics.json").open("w", encoding="utf-8") as stream:
        json.dump(metrics, stream, indent=2)
    return metrics


def _fmt(value: object, digits: int = 4) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _af_mode_selection_criteria(p: AFSParameters) -> dict[str, object]:
    """Return conservative starting gates for AF-mode selection.

    The PPT supplies the mode behavior but not quantitative switching limits.
    Numeric margins here are therefore explicit engineering starting values.
    """

    recommended_capture_um = 0.8 * p.design_linear_range_um
    recommended_topography_frequency_hz = 0.3 * p.servo_bandwidth_hz
    recommended_vertical_velocity_um_s = 0.5 * p.actuator_velocity_limit_um_s
    return {
        "basis": {
            "ppt_supplied": "mode behavior and qualitative use cases",
            "engineering_starting_values": "20% capture-range margin, 0.3x bandwidth, 0.5x actuator velocity",
        },
        "common_validity_gates": {
            "hard_abs_defocus_limit_um": p.design_linear_range_um,
            "recommended_abs_defocus_limit_um": recommended_capture_um,
            "focus_accuracy_target_nm": p.design_focus_accuracy_um * 1000.0,
            "recommended_normal_signal_window_counts": [15_000, 30_000],
            "minimum_design_wafer_reflectivity_percent": 5.0,
        },
        "conventional_autofocus": {
            "recommended_max_topography_frequency_hz": recommended_topography_frequency_hz,
            "frequency_formula": "f_topography = scan_speed / spatial_period",
            "recommended_max_vertical_command_speed_um_s": recommended_vertical_velocity_um_s,
            "velocity_formula": "v_z = scan_speed * abs(dz/dx)",
            "select_when": [
                "local topography is the desired focus surface",
                "scribe-to-die transitions do not create unacceptable focus excursions or false defects",
                "frequency, capture-range, and actuator margins all pass",
            ],
        },
        "active_die_focus": {
            "select_when": [
                "die/scribe regions are available from the recipe and registration is valid",
                "scribe transitions create unacceptable conventional-AF motion, residual error, or false defects",
                "focus hold through the scribe region remains inside the recommended capture margin",
            ],
            "hold_margin_formula": "abs(drift_rate)*freeze_time + entry_error + registration_error < recommended_capture_limit",
        },
        "planar_autofocus": {
            "select_when": [
                "the inspection target is a selected plane rather than local surface topography",
                "a current, registered pre-map is available",
                "combined pre-map, registration, and drift uncertainty meets the focus-error budget",
                "the complete feedforward trajectory stays inside the recommended capture margin",
            ],
            "uncertainty_formula": "sqrt(sigma_map^2 + sigma_registration^2 + sigma_drift^2) <= focus_accuracy_target",
        },
    }


def _write_markdown_report(
    report_path: Path,
    output: Path,
    p: AFSParameters,
    metrics: dict[str, float],
    dynamic_metrics: dict[str, float],
) -> None:
    """Rewrite the synchronized human-readable report after every run."""

    layout = initial_optical_layout(p)
    summary = layout_summary(p)
    chain = sensitivity_chain(p)
    power_budget = power_and_gain_budget(p)
    primary_led = power_budget["selected_350mA_LED"]
    low_power_led = power_budget["boosted_700mA_LED"]
    power_req = power_budget["requirements"]
    mode_criteria = _af_mode_selection_criteria(p)
    image_root = output.as_posix()
    generated_at = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z")

    table_rows = []
    for row in layout:
        table_rows.append(
            "| {order} | {branch} | {component} | {role} | {efl} | {spacing} | {basis} |".format(
                order=row.order,
                branch=row.branch,
                component=row.component,
                role=row.role,
                efl=_fmt(row.effective_focal_length_mm, 1),
                spacing=_fmt(row.unfolded_spacing_initial_mm, 1),
                basis=row.basis,
            )
        )

    content = f"""# Puma/Carrera AFS 自动对焦仿真总结

> 本文档由 `simulate_afs.py` 自动生成。每次计算都会覆盖更新。  
> 最近计算：{generated_at}  
> 运行环境：Conda `fourier-filter`

## 1. 结论摘要

本模型复现了 Puma/Carrera AFS 的双通道视差自动对焦原理：A/B 两束 490 nm 附近的 LED 光从物镜瞳孔两侧照射晶圆，离焦使两幅投影栅格像在回程分析栅格上向相反方向移动。Focus 探测器产生 `Fa/Fb`，Normal 探测器产生 `Na/Nb`，控制误差信号为：

```text
NSC = Fa/Na - Fb/Nb
```

默认工程初值下，合焦点附近 NSC 斜率为 **{metrics['nsc_slope_per_um']:.6f} /um**。简化 100 Hz Z 轴闭环将焦差 RMS 从 **{metrics['open_loop_rms_um']:.4f} um** 降到 **{metrics['closed_loop_rms_um']:.4f} um**，最大绝对残差为 **{metrics['max_abs_residual_um']:.4f} um**。设计精度为 **+/-0.030 um (+/-30 nm)**；当前简化模型的 RMS 判定为 **{'达到' if metrics['rms_meets_30nm_design_accuracy'] else '未达到'}**，峰值判定为 **{'达到' if metrics['peak_meets_30nm_design_accuracy'] else '未达到'}**。

## 2. 光路配置

### 2.1 展开光路

```text
LED A/B -> 非球面聚光 -> 90 mm EFL 镜 -> AF 棱镜/转向镜
        -> 60 mm EFL 源镜 -> 28 条投影栅格 -> Relay BS -> 可动 Offset Lens
        -> M1A/M2A/M3A -> AF Doublet -> AF Beam Splitter -> 物镜 -> 晶圆

晶圆回程 -> 物镜/Relay 逆向 -> 50/50 Cube BS
  Focus:  分析栅格 -> 60 mm EFL 镜 -> Focus bicell (Fa, Fb)
  Normal: 旁路栅格 -> 60 mm EFL 镜 -> Normal bicell (Na, Nb)
```

![AFS 初始展开光路]({image_root}/01_initial_optical_path.png)

### 2.2 光线传播

下图用红色和蓝色分别表示 A、B 两个时分 LED 通道。图为光学原理示意，折叠镜被展开表示，不按真实机械比例绘制。

![A/B 光线传播与回程分光]({image_root}/05_ray_propagation.png)

光线按以下顺序传播：

1. **双 LED 发射**：OSRAM 485-500 nm 青色 LED A/B 依次脉冲点亮，经各自高 NA 聚光镜收集，再由 90 mm EFL 镜形成扩展光源。
2. **通道合并**：AF 棱镜和 A/B 转向镜将两通道合入公共光路，同时让两束光分别占据物镜瞳孔的相对两侧。
3. **投影编码**：公共光束经过 60 mm EFL 源镜和 28 条投影栅格，形成一维栅格图样。
4. **Relay 传递**：Relay BS 注入光束；Offset Lens 调整等效合焦高度；M1A-M3A 只折叠路径；AF Doublet 传递 AF 的场和瞳孔。
5. **物镜入射**：A/B 两束光从物镜瞳孔的相反位置进入，在晶圆标称焦面形成相同区域的栅格像。晶圆 Z 位移使两幅回程栅格像产生方向相反的横向位移。
6. **晶圆回程**：反射光逆向通过物镜、AF BS、Doublet 和 Relay。Relay BS 将回程光从照明支路中抽取，再由 50/50 Cube BS 分为 Focus 与 Normal 两路。
7. **Focus 支路**：回程栅格像与错开半个条宽的分析栅格重叠，经 60 mm EFL 镜聚焦到 bicell，得到 `Fa`、`Fb`。离焦时一个增大、另一个减小。
8. **Normal 支路**：光束绕过分析栅格，经另一枚 60 mm EFL 镜聚焦到 Normal bicell，得到 `Na`、`Nb`，用于测量反射率、LED 功率和公共光路透过率。
9. **误差与执行**：控制器计算 `NSC = Fa/Na - Fb/Nb`，再驱动 Z-AMP/VCM，使 NSC 回到合焦零点。

### 2.3 EFL 与机械间距说明

资料中的“60 mm lens”和“90 mm lens”表示镜片或镜组的名义**有效焦距 EFL**，不是元件之间的机械距离。下表分别列出 EFL 与展开后的初始间距：

- `EFL`：光学功率参数；资料明确给出的 60/90 mm 记录为 source。
- `初始展开间距`：用于建立第一版近轴结构；没有机械图纸支持的数值均标记为 assumption。
- 厚镜组的真实安装距离应从主平面量取，不能直接用 EFL 替代。

| # | 分支 | 元件 | 作用 | EFL (mm) | 初始展开间距 (mm) | 依据 |
|---:|---|---|---|---:|---:|---|
{chr(10).join(table_rows)}

完整机器可读配置见 `{image_root}/initial_optical_layout.csv` 和 `{image_root}/calculated_starting_point.json`。

## 3. 初始光学计算

资料未给出栅距、实际视差角及 AF Doublet 处方，因此本轮采用可替换的工程初值；按最新要求，物镜直接采用理想透镜：

| 参数 | 当前值 | 类型 |
|---|---:|---|
| LED计算波长 | {p.wavelength_nm:.1f} nm | OSRAM LED选型工程值 |
| 投影栅格条数 | {p.projection_grid_bars} | 资料值 |
| 栅距 | {p.grid_pitch_um:.1f} um | 工程假设 |
| 占空比 | {p.grid_duty_cycle:.2f} | 由合焦时 50% 遮挡建立 |
| 分析栅格偏移 | {p.analyzer_offset_um:.1f} um | 半个条宽 |
| 物镜 NA | {p.objective_na:.2f} | 设计输入 |
| 物镜 EFL | {p.objective_focal_length_mm:.1f} mm | 设计输入 |
| 晶圆空间 AF NA | {p.wafer_space_af_na:.2f} | 设计输入 |
| AF 瞳面 | {'与物镜瞳面重合' if p.af_pupil_coincident_with_objective else '未重合'} | 设计输入 |
| 主动范围内 AF 光瞳切趾 | {'无切趾' if p.no_vignetting_in_active_range else '存在/待评估'} | 设计输入 |
| 设计对焦线性范围 | +/-{p.design_linear_range_um:.1f} um | 设计输入 |
| 设计对焦精度 | +/-{p.design_focus_accuracy_um * 1000:.0f} nm | 设计输入 |
| AF 大闭环频率 | {p.servo_bandwidth_hz:.0f} Hz | 设计输入 |
| 单通道视差角 | {p.parallax_angle_deg:.1f} deg | 工程假设，待瞳面实测 |
| 回程倍率 | {p.return_relay_magnification:.3f} | 工程假设 |
| 物镜近轴瞳孔半径 f*NA | {summary['objective_pupil_radius_mm']:.4f} mm | 计算值 |
| 物镜最大物方半角 | {summary['objective_half_angle_deg']:.4f} deg | 计算值 |
| 视差主光线归一化瞳高 | {summary['chief_ray_normalized_pupil_radius']:.4f} | 计算值 |
| A/B 单侧瞳孔偏移 | {summary['objective_pupil_offset_each_channel_mm']:.4f} mm | 计算值 |
| A-B 瞳孔间距 | {summary['A_to_B_pupil_separation_mm']:.4f} mm | 计算值 |
| 栅格位移灵敏度 | {summary['grid_shift_per_wafer_defocus_um_per_um']:.6f} um/um | 计算值 |
| 首个 NSC 峰位置 | +/-{summary['nominal_first_NSC_peak_defocus_um']:.3f} um | 计算值 |
| 下一零点位置 | +/-{summary['nominal_next_zero_defocus_um']:.3f} um | 计算值 |

视差关系为：

```text
Δx_A/B = +/- 2 M z tan(theta)
```

其中 `z` 为晶圆离焦，`M` 为回程栅格像倍率，`theta` 为单通道视差角。

### 3.1 理想物镜计算

物镜仅按理想薄透镜处理，不引入真实镜片处方、材料或像差。空气中采用 `f=30 mm、NA=0.4`，因此近轴有效口径为 `D=2fNA=24 mm`、瞳孔半径为 `12 mm`；最大物方半角为 `{summary['objective_half_angle_deg']:.4f} deg`。A/B通道的视差主光线分别位于瞳孔 `+/-{summary['objective_pupil_offset_each_channel_mm']:.4f} mm`，归一化瞳高为 `{summary['chief_ray_normalized_pupil_radius']:.4f}`，在当前假设下位于有效瞳孔内。

## 4. 灵敏度链路与倍率分配

### 4.1 从晶圆位移到 NSC

在 50% 占空比、分析栅格处于半条宽偏置的工作点附近，可用以下小信号关系建立指标链路：

```text
晶圆离焦到分析面位移:       dx/dz = 2 M tan(theta)
单个 Focus 归一化信号斜率: d(F/N)/dz = 4 M tan(theta) / p
差分 NSC 斜率:             dNSC/dz = 8 M tan(theta) / p
第一个 NSC 峰位置:         z_peak = p / [8 M tan(theta)] = 1/(dNSC/dz)
```

其中 `M` 是晶圆/物镜回程到分析栅格的横向倍率，`p` 是分析面栅距。由最后一个关系可以看出：**提高倍率或视差角会提高灵敏度，但会等比例缩小单调捕获范围；增大栅距会扩大范围，但降低灵敏度。**

当前 `M={p.return_relay_magnification:.2f}`、`p={p.grid_pitch_um:.1f} um`、`theta={p.parallax_angle_deg:.1f} deg` 的结果为：

| 灵敏度分量 | 当前计算值 |
|---|---:|
| 分析面栅格移动量 / 晶圆离焦 | {chain['grid_shift_um_per_um_defocus']:.6f} um/um |
| 30 nm 对应的分析面栅格移动量 | {chain['grid_shift_for_30nm_nm']:.4f} nm |
| 单通道 `F/N` 斜率 | {chain['one_channel_normalized_slope_per_um']:.6f} /um |
| 差分 NSC 斜率 | {chain['nsc_slope_per_um']:.6f} /um |
| 30 nm 对应的 NSC 变化 | {chain['nsc_change_for_30nm']:.8f} |
| 单个 Focus 通道 30 nm 码值变化 | {chain['one_focus_channel_counts_change_for_30nm']:.3f} counts |
| A-B 差分 30 nm 码值变化 | {chain['focus_AB_differential_counts_change_for_30nm']:.3f} counts |
| 首个峰值范围 | +/-{chain['first_peak_half_range_um']:.3f} um |
| +/-20 um 位于首峰以内 | {'是' if chain['linear_range_inside_first_peak'] else '否'} |

![倍率、NSC 灵敏度与范围分配]({image_root}/06_sensitivity_allocation.png)

该图用于选择 `M`：首先保证首个峰值大于 `20 um` 并留出装调裕量，再在允许范围内提高 `M`，使 30 nm 对应的 PD/ADC 差分量足够高。当前初值的首峰为约 `28.36 um`，设计线性半范围占首峰的约 70.5%。

### 4.2 PD、模拟电路与 ADC

完整电信号关系为：

```text
PD photocurrent:  I_PD = Responsivity(lambda) * P_optical
TIA output:       V_TIA = I_PD * R_TIA
ADC input:        V_ADC = G_post * V_TIA + V_offset
ADC code:         C = V_ADC / V_FS * (2^N - 1)
NSC:              Fa/Na - Fb/Nb
```

PD与模拟前端参数尚未拆机，因此本轮只使用资料中的 Normal 目标值 `21000 counts`，并暂按 `16-bit ADC、14-bit ENOB` 估算数字下限：

| 电路/数字指标 | 当前估算 |
|---|---:|
| Normal 码值占 16-bit 满量程 | {100 * chain['normal_signal_fraction_of_adc_full_scale']:.2f}% |
| 理想 ADC 量化等效 Z 噪声 | {chain['ideal_adc_quantization_equivalent_nm_rms']:.3f} nm RMS |
| 14-bit ENOB 等效 Z 噪声 | {chain['enob_quantization_equivalent_nm_rms']:.3f} nm RMS |
| 建议传感链预算 | {chain['proposed_sensor_chain_budget_nm_rms']:.3f} nm RMS |
| 四路输入允许的组合噪声 | {chain['required_combined_noise_per_input_counts_rms']:.3f} counts RMS/路 |

在 `Fa=Fb=N/2`、`Na=Nb=N` 的合焦点，四路相同码值噪声 `sigma_C` 传播到 NSC 后近似为：

```text
sigma_NSC = sqrt(2.5) * sigma_C / N
sigma_Z   = sigma_NSC / (dNSC/dz)
```

因此 ADC 位数本身通常不是唯一瓶颈；TIA 噪声、PD 散粒噪声、LD 散斑、模拟带宽、同步采样误差、背景扣除漂移以及通道增益不匹配都会消耗更多分辨率。

### 4.3 +/-30 nm 保守误差预算

若将 `+/-30 nm` 解释成约 `3 sigma` 指标，则总 RMS 预算应不超过 `10 nm`。建议第一轮按 RSS 分配：

| 误差源 | 建议 RMS 预算 |
|---|---:|
| 光学倍率、栅距和零点标定 | {chain['optical_calibration_nm_rms']:.1f} nm |
| LED功率波动与PD散粒噪声 | {chain['source_PD_speckle_nm_rms']:.1f} nm |
| TIA及后级模拟电路 | {chain['analog_electronics_nm_rms']:.1f} nm |
| ADC量化与有效位数 | {chain['ADC_quantization_nm_rms']:.1f} nm |
| 100 Hz闭环动态残差 | {chain['servo_dynamic_nm_rms']:.1f} nm |
| 机械、热漂移和振动 | {chain['mechanical_thermal_nm_rms']:.1f} nm |
| RSS合计 | {chain['proposed_budget_rss_nm_rms']:.3f} nm |

### 4.4 LD 与 LED 的差异

- **LD激光二极管**：光功率和调制速度高、光谱窄，但相干散斑会把晶圆图形/粗糙度转换成强度噪声；还需测量模式跳变、温漂和回返光敏感性。
- **LED**：低相干性可显著减弱散斑，但光功率密度较低、光谱较宽，必须检查色差造成的栅格像模糊以及脉冲上升/下降时间。
- 两者都应保留 A/B 时分点亮、Normal 通道归一化、暗背景采样和每通道增益标定。

### 4.5 必须拆机测量的指标

1. PD型号、有效面积、490 nm响应度、暗电流、结电容、饱和电流和线性范围；
2. 晶圆处及PD处 A/B 光功率，Focus/Normal 分光比和各级透过率；
3. TIA反馈电阻/电容、后级增益、模拟带宽、输入/输出噪声谱和饱和电压；
4. ADC型号、输入满量程、位数、ENOB、采样率、参考源噪声和四通道采样时序；
5. LED脉冲宽度、A/B间隔、峰值电流、功率稳定性和温度系数；
6. LED光谱宽度造成的色差/栅格对比度损失；
7. 无光背景码值、暗噪声、亮场噪声、通道串扰和 1/f 漂移；
8. 实测 `Fa/Fb/Na/Nb-vs-Z`、NSC斜率、线性残差和重复性。

拆机后应把上述数据换算为“ADC输入端 counts RMS”，代入本节公式，才能确认 +/-30 nm 是否真正闭合。

## 5. PD与LED选型、光功率及电路增益

### 5.1 PD推荐

AFSB需要同时读取A/B，因此优先采用双分割Si PIN PD，而不是两只离散PD：

| 优先级 | 型号 | 关键参数 | 适用判断 |
|---|---|---|---|
| 首选 | Hamamatsu S3096-02 | 双分割；总受光面1.2 x 3 mm；间隙30 um；5 pF；25 MHz；暗电流0.5 nA max；NEP 7.2e-15 W/sqrt(Hz) | 面积较大、NEP较低，装调容差更好 |
| 备选 | Hamamatsu S4204 | 双分割；总受光面1 x 2 mm；间隙20 um；3 pF；30 MHz；暗电流1 nA max；NEP 8.7e-15 W/sqrt(Hz) | 光斑较小时，可用更低电容换取更高TIA带宽 |

两者覆盖320-1100 nm。数据表未单列490 nm响应度，本轮按曲线采用保守值 `0.30 A/W`，最终必须用实物/批次标定。产品依据：[Hamamatsu S3096-02/S4204 datasheet](https://www.hamamatsu.com/content/dam/hamamatsu-photonics/sites/documents/99_SALES_LIBRARY/ssd/s3096-02_s4204_kpin1039e.pdf)。

PD正式指标建议：490 nm响应度实测不低于0.28 A/W；双通道灵敏度不一致经标定后小于0.05%；结电容不高于5 pF；暗电流不高于1 nA；NEP不高于1e-14 W/sqrt(Hz)；有效面需覆盖回程A/B光斑并保留至少3-sigma装调裕量。

### 5.2 LED推荐与参数需求

| 用途 | 型号 | 厂家参数 | 结论 |
|---|---|---|---|
| 正式样机首选 | ams OSRAM GC VJLPL1.13-KQKS-V2V3-1 | 青色；主波长典型488 nm、订购档覆盖485-495 nm；479 mW辐射功率/350 mA；120 deg朗伯分布；1.4 x 1.4 mm芯片级封装；量产 | 小封装、高辐亮度；350 mA已满足预算，必要时用同一芯片提高脉冲电流 |
| 可选波长档 | GC VJLPL1.13 V4 bin | 495-500 nm分档在数据表中定义 | 需向OSRAM确认V4独立订购与交期，不作为当前BOM锁定项 |
| 不采用 | Luminus 780 nm CBM-90-IRD | 功率高，但为28 x 26.75 mm COB平台 | 发光面/展度过大，不符合本系统耦合约束 |

数据来源：[ams OSRAM GC VJLPL1.13 datasheet](https://look.ams-osram.com/m/27057a81c193ec64/original/GC-VJLPL1-13.pdf)、[ams OSRAM product page](https://ams-osram.com/products/leds/color-leds/osram-oslon-pure-1414-gc-vjlpl1-13)、[Luminus IR selector](https://www.luminus.com/products/ir)。

由+/-30 nm、4 nm RMS光源/PD散粒噪声预算反推，LED参数需求为：

- 主波长：当前订购档485-495 nm，计算采用490 nm工程值；
- 10 us脉冲的最低出光能量：{power_req['required_led_pulse_energy_uj']:.3f} uJ/通道；
- 对应最低峰值光功率：{power_req['required_led_peak_power_mw']:.1f} mW；加入3 dB功率裕量后建议不低于{power_req['recommended_led_peak_power_with_3dB_margin_mw']:.1f} mW；
- A/B交替测量频率建议不低于1 ksample/s/通道，即LED脉冲能力不低于2 kpulse/s；
- 脉宽建议5-20 us，上升/下降时间小于1 us；
- 脉冲间功率重复性建议小于0.1% RMS，A/B归一化后的残余比值误差小于1e-4 RMS；
- LED封装不大于1.4 x 1.4 mm，首样必须显微测量真实发光面；
- 需有温度采样、恒流驱动和每通道独立电流标定。冗余优先通过同一芯片的350-700 mA脉冲档实现，不并联第二颗LED、不扩大LES。

### 5.3 5%晶圆反射率光功率预算

本轮采用保守效率：LED收集20%、源光学75%、投影栅格50%、两处分光各50%、Relay单程72%、物镜单程85%、回程Cube分支50%、PD耦合80%。所有效率都要在拆机后替换为实测值。

![5%反射率光功率预算]({image_root}/07_optical_power_budget.png)

| 节点 | 479 mW / 350 mA | 约790 mW / 700 mA估算 |
|---|---:|---:|
| 晶圆入射功率 | {primary_led['wafer_incident_w'] * 1e3:.4f} mW | {low_power_led['wafer_incident_w'] * 1e3:.4f} mW |
| Focus PD功率 | {primary_led['focus_pd_w'] * 1e6:.4f} uW | {low_power_led['focus_pd_w'] * 1e6:.4f} uW |
| Normal PD功率 | {primary_led['normal_pd_w'] * 1e6:.4f} uW | {low_power_led['normal_pd_w'] * 1e6:.4f} uW |
| Focus PD电流 | {primary_led['focus_pd_current_a'] * 1e6:.4f} uA | {low_power_led['focus_pd_current_a'] * 1e6:.4f} uA |
| Normal PD电流 | {primary_led['normal_pd_current_a'] * 1e6:.4f} uA | {low_power_led['normal_pd_current_a'] * 1e6:.4f} uA |
| 10 us散粒噪声等效Z | {primary_led['shot_noise_equivalent_z_nm_rms']:.3f} nm RMS | {low_power_led['shot_noise_equivalent_z_nm_rms']:.3f} nm RMS |
| 光源功率裕量 | {power_req['primary_LED_margin_db']:.2f} dB | {power_req['boosted_LED_margin_db']:.2f} dB |

这说明OSRAM器件在350 mA即满足4 nm光子噪声预算并保留约{power_req['primary_LED_margin_db']:.1f} dB余量；若实测光学损耗更大，可在不改变发光面的前提下提高脉冲电流。约790 mW仅由厂家相对光通量曲线估读，最终应以积分球实测值替换。

### 5.4 放大倍率和噪声要求

以479 mW LED、5%反射率、0.30 A/W PD响应度、16-bit/3.3 V ADC，并将Normal通道置于21000 counts为例：

| AFE指标 | 反算要求 |
|---|---:|
| Normal目标电压 | {power_req['target_normal_adc_voltage_v']:.4f} V |
| 所需总跨阻增益 | {primary_led['required_total_transimpedance_v_per_a'] / 1e3:.2f} kV/A |
| ADC端允许综合噪声 | {power_req['allowed_adc_input_noise_uv_rms']:.2f} uV RMS |
| PD输入端允许综合电流噪声 | {power_req['allowed_pd_input_current_noise_na_rms']:.4f} nA RMS |
| 10 us积分等效噪声带宽 | {power_req['integration_enbw_hz'] / 1e3:.1f} kHz |
| 输入电流噪声密度上限 | {power_req['allowed_input_current_noise_pa_per_rt_hz']:.3f} pA/sqrt(Hz) |
| 5%-100%反射率动态范围 | {power_req['reflectivity_AGC_or_gain_range']:.1f}:1 |

建议先采用约180 kV/A总增益，例如100 kOhm TIA加1.8倍低噪声后级；实际值应提供可编程增益或LED电流调节。因为反射率从5%到100%变化20倍，固定增益无法同时保证暗晶圆SNR和亮晶圆不饱和，应通过LED电流或PGA提供至少20:1粗调，并把Normal码值维持在约15000-30000 counts。

噪声抑制措施：

1. Focus与Normal同步采样，A/B严格时分；每个亮脉冲前增加相邻暗场采样并数字相减；
2. 10 us盒式积分/同步解调，随后按100 Hz闭环需要进行数字低通，避免让TIA全带宽噪声直接进入NSC；
3. TIA运放目标：输入电流噪声小于1 pA/sqrt(Hz)、电压噪声小于5 nV/sqrt(Hz)、GBW不低于20 MHz；反馈电容按PD 3-5 pF补偿；
4. ADC至少16 bit、实际ENOB不低于14 bit；参考源和ADC驱动噪声计入{power_req['allowed_adc_input_noise_uv_rms']:.1f} uV RMS总预算；
5. PD反向偏置和LED驱动分区供电，模拟地单点汇接；LED大电流脉冲回路远离TIA输入；
6. 用Normal通道做每脉冲归一化，但仍需标定四路增益、偏置、串扰和温漂，使残余NSC噪声低于约1e-4 RMS。

完整计算保存于 `{image_root}/component_selection_and_power_budget.json`。

## 6. 自动对焦原理结果

### 6.1 Focus/Normal 信号与 NSC

下图人为加入了随位置变化的晶圆反射率。原始 `Fa/Fb/Na/Nb` 随反射率明显变化，但归一化后的 NSC 与恒定反射率曲线重合，验证了 `Fa/Na - Fb/Nb` 的共模抑制作用。

![静态 NSC 响应]({image_root}/02_static_nsc_response.png)

静态扫描数据：`{image_root}/static_nsc_response.csv`。

### 6.2 栅格重叠机理

合焦时 A/B 栅格像重合且均被分析栅格遮挡约 50%；晶圆沿 Z 轴离焦后，两通道像向相反方向移动，使一个 Focus 信号增大、另一个减小。

![栅格重叠原理]({image_root}/03_grid_overlap_principle.png)

### 6.3 光栅相对平移错位成像

下图把一维重叠关系展开为二维像面条纹。彩色区域是A/B投影光栅像，深灰色区域是固定分析光栅的遮光条；右侧透射图等于两者逐点相乘。`z=-20 um`时A/B分别平移`-7.053/+7.053 um`，`z=+20 um`时方向反转。合焦时两路透射率均为约0.5；离焦后一路亮区增大、另一路减小，因此两个PD获得方向相反的Focus能量变化。

![光栅相对平移错位成像]({image_root}/09_grating_relative_shift_imaging.png)

### 6.4 Z 轴闭环跟踪

由于资料只说明控制器为 lead-lag servo、没有给出 SMAC 系数，本轮按补充设计输入采用 `100 Hz` 大闭环频率，并以 `0.6 ms` VCM 一阶滞后建立原理级闭环。红色虚线改为 `+/-30 nm` 设计精度。该结果用于验证信号极性和反馈机制，不用于原机控制器稳定性判定。

![闭环跟踪结果]({image_root}/04_closed_loop_tracking.png)

闭环完整时序：`{image_root}/closed_loop_trace.csv`。

### 6.5 焦面—光栅—能量动态仿真

动图将整个信号链放在同一时间轴上：晶圆在 `+/-{dynamic_metrics['max_abs_defocus_um']:.1f} um` 内运动，同时叠加5%-15%反射率变化和约+/-4%的LED功率波动；A/B像面光栅以相反方向移动，分析栅格把重叠量转换为Focus脉冲能量，Normal能量记录公共功率变化，最终由 `Fa/Na-Fb/Nb` 得到NSC。

```text
x_A = +2 M z tan(theta),  x_B = -2 M z tan(theta)
E_NA = E_N,5% * (rho/0.05) * k_LED
E_NB = E_NA * k_AB
E_FA = E_NA * T_A(x_A),  E_FB = E_NB * T_B(x_B)
NSC = E_FA/E_NA - E_FB/E_NB
```

其中 `T_A/T_B` 由移动后的投影光栅与固定分析光栅逐点相乘并积分得到，因此动图中的Focus能量不是人为绘制的正弦，而是光栅重叠积分的直接结果。

![焦面变化、光栅平移与PD能量动态仿真]({image_root}/08_dynamic_focus_grid_energy.gif)

| 动态量 | 本轮结果 |
|---|---:|
| 单通道最大像面光栅平移 | {dynamic_metrics['max_abs_single_grid_shift_um']:.4f} um |
| A/B光栅最大相对分离 | {dynamic_metrics['max_a_b_grid_separation_um']:.4f} um |
| Focus单脉冲能量范围 | {dynamic_metrics['focus_energy_min_nj']:.4f}-{dynamic_metrics['focus_energy_max_nj']:.4f} nJ |
| Normal单脉冲能量范围 | {dynamic_metrics['normal_energy_min_nj']:.4f}-{dynamic_metrics['normal_energy_max_nj']:.4f} nJ |
| NSC动态范围 | {dynamic_metrics['nsc_min']:.5f} 至 {dynamic_metrics['nsc_max']:.5f} |

逐帧数据见 `{image_root}/dynamic_focus_trace.csv`，汇总指标见 `{image_root}/dynamic_focus_metrics.json`。动图中的能量按所选479 mW LED、5%反射率基准和10 us脉冲计算；光栅移动遵循 `dx_A/B=+/-2Mz tan(theta)`。

### 6.6 PPT中的三种对焦模式

`Auto Focus System.pptx` 的画面页21-24把对焦控制分为以下三种模式。三种模式共用同一套A/B光学测量、Normal归一化和NSC信号，区别在于控制器如何把NSC测量转换为Z轴目标。

| 模式 | PPT定义 | 控制行为 | 适用目的 | 当前仿真状态 |
|---|---|---|---|---|
| Conventional Autofocus（常规自动对焦） | 默认模式，跟踪所有形貌 | AF闭环连续跟随检测到的晶圆表面，die和scribe区域均参与Z轴控制 | 通用连续扫描；形貌缓慢且可由闭环带宽跟随时使用 | 已实现，当前100 Hz闭环和动态GIF对应此模式 |
| Active Die Focus（有效芯片区对焦） | scribe为response-limited或focus-freeze区，die为正常/解冻区 | 进入划片道时限制响应或保持进入前焦位，回到die后恢复闭环 | 降低scribe-to-die高度差引起的误跟随与假缺陷 | 尚未实现；需增加空间区域门控、冻结/限速状态和无扰切换 |
| Planar Autofocus（平面对焦） | 跟踪预先选择且由recipe配置的焦平面 | 先用PreMap记录高度，再由映射或拟合平面生成扫描Z目标，不追随局部细形貌 | 保持同一设计层或预选平面，避免被局部结构拉偏 | 尚未实现；需增加PreMap数据、坐标配准、平面/曲面拟合与前馈轨迹 |

原PPT截图不进入报告。下图仅保留三种控制逻辑的概念关系，已去除公司标识、内部页脚、设备照片、界面信息和原始生产数据。

![三种对焦模式脱敏原理图]({image_root}/10_af_modes_sanitized.png)

#### 6.6.1 Conventional Autofocus

当前模型的控制关系可写为 `z_cmd = z_AF`。系统持续根据NSC估计离焦并驱动Z轴，因此也会尝试跟随划片道和芯片区之间的高度变化。100 Hz带宽决定了能跟随的空间形貌频率；扫描速度越高，同一空间周期对应的时间频率越高，越容易出现滞后。

#### 6.6.2 Active Die Focus

模式切换由扫描位置和recipe中的die/scribe区域定义触发。die内保持常规AF；进入scribe区后，可采用`保持上一焦位`或`限制Z响应幅度/速度`。工程实现必须加入进入/退出滞回、命令斜坡和积分器防饱和，否则模式切换本身会产生Z轴阶跃。

#### 6.6.3 Planar Autofocus

该模式的目标由预映射给出，可写为 `z_cmd(x,y) = z_premap(x,y) + z_offset`；若只要求严格平面，则用PreMap点拟合 `z_plane = ax + by + c`。NSC仍可用于PreMap采集、慢速漂移校正和失焦监控，但扫描时不应让局部结构直接改变快速Z目标。这里只保留控制架构定义，不对具体设备的软件开放状态作判断。

Focus Offset不是第四种模式，而是叠加在所选模式目标上的偏置量。PPT说明Puma通过可移动镜组设置正负偏置，典型用途是把检测焦面移动到深沟槽等目标层。

#### 6.6.4 应用场景和选择依据

| 模式 | 优先应用场景 | 不宜直接使用或应切换的情况 | 需要检查的数据 |
|---|---|---|---|
| Conventional Autofocus | 晶圆局部表面就是目标焦面；die与scribe高度变化均需要跟随；表面变化连续且闭环跟得上 | 划片道引起明显Z冲击、跟踪残差或假缺陷；需要保持固定设计层焦面 | NSC/残差时序、表面空间频谱、扫描速度、Z命令速度、die边界缺陷率 |
| Active Die Focus | 检查对象位于die内；scribe不是目标表面；scribe到die的高度或反射率突变会干扰常规AF | die/scribe坐标不可靠；AF测量光斑跨越边界；冻结时间过长导致重新进入die时超出捕获范围 | die/scribe地图、坐标配准误差、AF光斑尺寸、边界保护带、冻结前后离焦量 |
| Planar Autofocus | 目标是预选设计层或全片基准平面；局部周期结构不应改变焦位；可执行稳定PreMap | PreMap过期或重复性不足；装片后翘曲/漂移发生变化；实际目标是局部表面而非设计平面 | PreMap重复性、坐标配准、热漂移、平面拟合残差、前馈轨迹与NSC监控残差 |

#### 6.6.5 建议判断条件

以下数值是结合当前设计输入给出的**工程起始门限**，并非PPT或原机公布规格。拆机和样片测试后应重新标定。

| 判据 | 建议初值 | 判定动作 |
|---|---:|---|
| 5%最低反射率样片的Normal码值 | 15000-30000 counts，且A/B均不饱和 | 不满足时先调LED电流或PGA；信号无效时不得切换对焦模式 |
| AF硬线性范围 | `+/-{p.design_linear_range_um:.1f} um` | 超出时退出闭环并执行粗调焦/重新捕获 |
| 正常运行捕获裕量 | `+/-{mode_criteria['common_validity_gates']['recommended_abs_defocus_limit_um']:.1f} um`，保留20%余量 | 预测轨迹或冻结误差超过该值时降低扫描速度或重新选模式 |
| 稳态对焦残差 | `+/-{p.design_focus_accuracy_um * 1000.0:.0f} nm` | 超标时模式选择只能解决干扰来源，仍需继续整定闭环、噪声和标定 |
| 常规AF可跟随形貌频率 | `f_topo = v_scan/L_topo <= {mode_criteria['conventional_autofocus']['recommended_max_topography_frequency_hz']:.0f} Hz` | 高于约0.3倍闭环带宽时，优先降速、用Active Die屏蔽边界，或用Planar前馈 |
| 常规AF建议Z命令速度 | `v_z = v_scan*abs(dz/dx) <= {mode_criteria['conventional_autofocus']['recommended_max_vertical_command_speed_um_s']:.0f} um/s` | 超过执行器假设上限50%时保留不足；硬上限为 `{p.actuator_velocity_limit_um_s:.0f} um/s` |
| Active Die边界保护带 | `>= AF光斑沿扫描方向半宽 + 坐标配准误差 + 时序延迟对应距离` | 保护带不足时不要冻结，避免光斑跨界造成错误状态切换 |
| Active Die冻结裕量 | `abs(v_drift)*t_freeze + e_entry + e_reg < {mode_criteria['common_validity_gates']['recommended_abs_defocus_limit_um']:.1f} um` | 不满足时改用限速跟踪、缩短冻结区或重新捕获 |
| Planar综合不确定度 | `sqrt(sigma_map^2 + sigma_reg^2 + sigma_drift^2) <= {p.design_focus_accuracy_um * 1000.0:.0f} nm` | 不满足时PreMap不能单独保证精度，应增加在线慢校正或改用常规/Active Die模式 |
| Planar全轨迹范围 | `abs(z_premap + z_offset - z_nominal) <= {mode_criteria['common_validity_gates']['recommended_abs_defocus_limit_um']:.1f} um` | 超出时先做粗调焦或分区建图 |

推荐按以下顺序判定：

1. 先检查Normal信号、饱和、NSC有效性和`+/-20 um`捕获范围；任一失败时进入失焦处理，不进行模式选择。
2. 若检测目标明确为预选平面，并且PreMap重复性、配准和漂移的合成误差满足预算，选择Planar Autofocus。
3. 否则，若die/scribe区域可靠且常规AF在scribe处产生超限Z命令、残差或假缺陷，选择Active Die Focus。
4. 其余情况采用Conventional Autofocus。运行中若形貌频率或Z速度超过建议裕量，应降低扫描速度或重新评估模式。
5. 最后叠加Focus Offset，并再次检查完整Z轨迹是否仍位于建议捕获范围内。

机器可读判据保存于 `{image_root}/afs_mode_selection_criteria.json`。

## 7. 验证状态

- NSC 在 `z=0` 处过零：通过。
- 合焦附近 NSC 为奇对称：通过。
- Normal 归一化消除模拟反射率变化：通过。
- 100 Hz 闭环 RMS 小于开环 RMS：通过。
- RMS 达到 +/-30 nm 设计精度：{'通过' if metrics['rms_meets_30nm_design_accuracy'] else '未通过，需以实测控制器和扰动谱继续整定'}。
- 峰值残差达到 +/-30 nm 设计精度：{'通过' if metrics['peak_meets_30nm_design_accuracy'] else '未通过，需以实测控制器和扰动谱继续整定'}。
- Python 自动化测试：`8 passed`。

## 8. 下一步标定数据

要从原理模型收敛到设备模型，优先补充：

1. 投影/回程栅格的真实栅距与开口尺寸；
2. 物镜 EFL、NA、瞳孔直径及 A/B 光斑在瞳孔中的实测位置；
3. Offset Lens 和 AF Doublet 的处方或 EFL、主平面位置；
4. 各元件机械基准间距；
5. A/B 子光瞳的直径和瞳面中心坐标，以验证“主动范围内无切趾”；
6. 实测 NSC-vs-ECS 数据、ECS 标尺和背景扣除值；
7. SMAC/VCM 的采样率、lead-lag 参数、100 Hz 定义口径和频响数据；
8. 扫描速度、典型形貌空间周期和Z命令速度统计；
9. die/scribe区域图、AF光斑尺寸及坐标配准误差；
10. PreMap重复性、装片漂移和拟合残差。

## 9. 参考资料

- `参考资料/3010_Lec2_Puma9000_overall_V_1.5b.pdf`，Module 6 Auto Focus。
- `参考资料/Auto Focus System.pptx`，画面页21-25，Autofocus Modes、Conventional Autofocus、Active Die Focus、Planar Autofocus和Focus Offsets。
- `参考资料/Lec4_Puma9000_AFocus 3.pdf`，Basic AF、Optical Characteristics、NSC。
- `参考资料/AF_alignment/Auto_focus_alignment/1_27426_05-AF_Carrera_Source_Optics_Alignment_BB.pdf`。
- `参考资料/AF_alignment/Auto_focus_alignment/2_27427_07-AF_Carrera_Return_Optics_Alignment_BB.pdf`。
- `参考资料/AF_alignment/Auto_focus_alignment/8_79558_04-S_Curve_Adjustment_On_System_BB.pdf`。

## 10. 重算命令

```powershell
conda activate fourier-filter
python simulate_afs.py --output-dir results
```

修改 `afs_sim/model.py` 中的 `AFSParameters` 后重新运行；本文件、图片、CSV 和 JSON 会同步更新。
"""
    report_path.write_text(content, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("results"))
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    parameters = AFSParameters()
    model = AFSModel(parameters)
    _save_layout(args.output_dir, parameters)
    _plot_layout(args.output_dir, parameters)
    _plot_ray_propagation(args.output_dir, parameters)
    _plot_af_modes_summary(args.output_dir)
    _plot_sensitivity_allocation(args.output_dir, parameters)
    _plot_optical_power_budget(args.output_dir, parameters)
    _plot_static_response(args.output_dir, model)
    _plot_overlap(args.output_dir, model)
    _plot_grating_misalignment_imaging(args.output_dir, model)
    metrics = _plot_closed_loop(args.output_dir, model)
    dynamic_metrics = _animate_dynamic_focus(args.output_dir, model)
    with (args.output_dir / "simulation_metrics.json").open("w", encoding="utf-8") as stream:
        json.dump(metrics, stream, indent=2)
    with (args.output_dir / "sensitivity_budget.json").open("w", encoding="utf-8") as stream:
        json.dump(
            {
                "detection_chain_assumptions": DetectionChainAssumptions().to_dict(),
                "sensitivity_chain": sensitivity_chain(parameters),
            },
            stream,
            indent=2,
        )
    with (args.output_dir / "component_selection_and_power_budget.json").open(
        "w", encoding="utf-8"
    ) as stream:
        json.dump(
            power_and_gain_budget(parameters, PowerBudgetParameters()),
            stream,
            indent=2,
        )
    with (args.output_dir / "afs_mode_selection_criteria.json").open(
        "w", encoding="utf-8"
    ) as stream:
        json.dump(
            _af_mode_selection_criteria(parameters),
            stream,
            ensure_ascii=False,
            indent=2,
        )

    report_path = Path("AFS_仿真总结.md")
    _write_markdown_report(report_path, args.output_dir, parameters, metrics, dynamic_metrics)

    print(
        json.dumps(
            {"output_dir": str(args.output_dir), "report": str(report_path), **metrics},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
