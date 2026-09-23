# Puma/Carrera AFS 自动对焦一阶仿真

本项目依据随附资料中的 Puma/Carrera 自动对焦章节，建立一个可复现、可标定的 Python 初始模型。它覆盖：

- 485-500 nm、A/B 双 LED、物镜瞳孔两侧入射的双通道视差法；
- 28 条投影栅格、分析/回程栅格相差半个条宽；
- 回程光经 50/50 分光后进入 Focus 与 Normal 两条 60 mm 探测支路；
- `NSC = Fa/Na - Fb/Nb` 对晶圆反射率和 LED 输出变化的抑制；
- NSC 零点附近的 Z 高度测量，以及简化 SMAC -> Z-AMP -> VCM 闭环跟踪。

补充设计输入已纳入模型：物镜 NA 0.4、EFL 30 mm、晶圆空间 AF NA 0.4、AF/物镜瞳面重合、主动范围内无切趾、线性范围 +/-20 um、精度 +/-30 nm、大闭环频率 100 Hz。

## 环境

已验证现有 Conda 环境 `fourier-filter` 可直接共用，包含 Python 3.13、NumPy、SciPy、Matplotlib、PyYAML 和 pytest。无需新建第二套环境：

```powershell
conda activate fourier-filter
python simulate_afs.py --output-dir results
pytest -q
```

如需在另一台机器补齐依赖，可在项目目录执行：

```powershell
conda env update -n fourier-filter -f environment.yml
```

该命令不使用 `--prune`，不会主动删除原傅里叶仿真环境中的其他包。

## 模型与初始光路

展开后的初始结构为：

```text
LED A/B -> 非球面聚光 -> 90 mm 镜 -> AF 棱镜/转向镜
        -> 60 mm 源镜 -> 28 条投影栅格 -> Relay BS -> 可动 Offset Lens
        -> M1A/M2A/M3A -> AF Doublet -> AF Beam Splitter -> 物镜 -> 晶圆

晶圆回程 -> 物镜/Relay 逆向 -> 50/50 Cube BS
  Focus:  分析栅格 -> 60 mm 镜 -> Focus bicell (Fa, Fb)
  Normal: 旁路栅格 -> 60 mm 镜 -> Normal bicell (Na, Nb)
```

模型采用视差近似：

```text
分析面栅格位移 Δx_A/B = +/- 2 M z tan(theta)
NSC = Fa/Na - Fb/Nb
```

默认 `theta=10 deg`、回程倍率 `M=1`，因此每 1 um 晶圆离焦使 A/B 图像分别移动约 0.353 um。默认栅距 40 um、50% 占空比，分析栅格偏置 10 um；预计首个 NSC 峰约在 `+/-28.4 um`，下一零点约在 `+/-56.7 um`。这些数值是用于启动仿真的工程初值，不是原机处方。

## 输出

运行后在 `results/` 生成：

- `initial_optical_layout.csv`：逐元件光路表，每个值标明资料来源或假设；
- `calculated_starting_point.json`：初始参数和视差灵敏度计算；
- `01_initial_optical_path.png`：展开光路结构；
- `02_static_nsc_response.png`：Fa/Fb、Na/Nb、归一化信号与 S 曲线；
- `03_grid_overlap_principle.png`：正离焦、合焦、负离焦时 A/B 栅格相反移动；
- `04_closed_loop_tracking.png`：简化 Z 轴闭环跟踪；
- `05_ray_propagation.png`：采用项目内参考图 `assets/05_ray_propagation_reference.png` 的完整AFS光路与回程分光；
- `06_sensitivity_allocation.png`：回程倍率、NSC斜率、线性范围和30 nm码值变化的权衡；
- `sensitivity_budget.json`：PD/模拟电路/ADC拆机前的灵敏度与误差预算基线；
- `07_optical_power_budget.png`：OSRAM 490 nm附近LED在350/700 mA档的逐级光功率；
- `08_dynamic_focus_grid_energy.gif`：焦面变化、A/B像面光栅反向平移、PD脉冲能量和NSC的同步动图；
- `09_grating_relative_shift_imaging.png`：负离焦、合焦、正离焦时，A/B投影光栅与固定分析光栅的二维错位像及透射亮区；
- `10_af_modes_sanitized.png`：不含品牌、内部页脚和设备截图的三种对焦模式原理对比；
- `afs_mode_selection_criteria.json`：三种对焦模式的应用条件、公共有效性门限和工程初始判据；
- `dynamic_focus_trace.csv`、`dynamic_focus_metrics.json`：动图对应的逐帧数据和汇总结果；
- `component_selection_and_power_budget.json`：LED/PD选型、散粒噪声、TIA增益和噪声反算；
- 两个 CSV 数据文件和 `simulation_metrics.json`，便于后续与实测 S 曲线拟合。
- 项目根目录的 `AFS_仿真总结.md`：自动汇总光路配置、光路图、计算参数和结果；每次运行都会覆盖更新。

## 资料约束与工程假设

资料明确给出了系统拓扑、原机780 nm、60/90 mm 镜、28 条栅格、半条宽偏置、Focus/Normal 归一化和 `+/-1 um` 跟踪目标；当前方案按用户要求改为490 nm附近LED、物镜使用理想透镜。资料仍未给出栅距、视差角、AF Doublet 焦距、各机械坐标及 SMAC 控制器系数。因此：

- `AFSParameters` 中上述缺失量均集中标注为 `assumption`；
- 光路 CSV 中每行 `basis` 字段区分 `source` 与 `assumption`；
- 当前闭环是带 VCM 一阶滞后的带宽模型，只用于原理验证，不能代替原机稳定性设计；
- 后续只需用实测栅距、瞳孔位置、物镜焦距、S 曲线峰位和频响替换这些参数，即可逐步收敛到设备模型。

参考文件：`参考资料/3010_Lec2_Puma9000_overall_V_1.5b.pdf` 的 Module 6，以及 `参考资料/Lec4_Puma9000_AFocus 3.pdf` 和 AF alignment 下的 Source、Return、S-Curve 对准资料。
