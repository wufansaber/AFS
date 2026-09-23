# Puma/Carrera AFS 自动对焦仿真总结

> 本文档由 `simulate_afs.py` 自动生成。每次计算都会覆盖更新。  
> 最近计算：2026-09-14 10:44:10 +0800  
> 运行环境：Conda `fourier-filter`

## 1. 结论摘要

本模型复现了 Puma/Carrera AFS 的双通道视差自动对焦原理：A/B 两束 490 nm 附近的 LED 光从物镜瞳孔两侧照射晶圆，离焦使两幅投影栅格像在回程分析栅格上向相反方向移动。Focus 探测器产生 `Fa/Fb`，Normal 探测器产生 `Na/Nb`，控制误差信号为：

```text
NSC = Fa/Na - Fb/Nb
```

默认工程初值下，合焦点附近 NSC 斜率为 **0.035281 /um**。简化 100 Hz Z 轴闭环将焦差 RMS 从 **0.4096 um** 降到 **0.0421 um**，最大绝对残差为 **0.1029 um**。设计精度为 **+/-0.030 um (+/-30 nm)**；当前简化模型的 RMS 判定为 **未达到**，峰值判定为 **未达到**。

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

![AFS 初始展开光路](results/01_initial_optical_path.png)

### 2.2 光线传播

下图用红色和蓝色分别表示 A、B 两个时分 LED 通道。图为光学原理示意，折叠镜被展开表示，不按真实机械比例绘制。

![A/B 光线传播与回程分光](results/05_ray_propagation.png)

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
| 1 | source A/B | OSRAM cyan LED A and LED B (485-500 nm) | time-separated illumination | - | - | selected component |
| 2 | source A/B | aspheric condenser | collect each LED | 6.0 | 6.0 | assumption |
| 3 | source A/B | 90 mm lens | form extended source at AF aperture | 90.0 | 40.0 | source focal / assumed spacing |
| 4 | source merge | AF prism + A/B turning mirrors | place A/B on opposite pupil halves | - | 90.0 | source topology / assumed spacing |
| 5 | source common | source 60 mm lens | collimate source illumination into relay | 60.0 | 60.0 | source focal / focal spacing |
| 6 | source common | projection grid (28 bars) | encode 1-D grid | - | 60.0 | source count / focal spacing |
| 7 | relay common | relay beam splitter | inject source; extract wafer return | - | 5.0 | source topology / assumed spacing |
| 8 | relay common | movable focus-offset lens | set servo focus height | 200.0 | 195.0 | legacy 200 mm name / assumption |
| 9 | relay common | M1A-M2A-M3A fold mirrors | fold relay without optical power | - | 150.0 | source topology / assumed unfolded length |
| 10 | relay common | AF doublet | relay AF pupil and field | 100.0 | 150.0 | source topology / assumed focal |
| 11 | objective | AF beam splitter | couple AF into ideal objective | - | 100.0 | source topology / assumed spacing |
| 12 | objective | ideal thin objective | f=30 mm, NA=0.4; project grid and collect reflection | 30.0 | - | user design input; ideal-lens model |
| 13 | sample | wafer | AF NA 0.4; Z displacement produces parallax shift | - | - | user design input NA; working distance TBD |
| 14 | return common | objective + relay (reverse) | re-image reflected A/B grids | - | - | reciprocity |
| 15 | return split | 50/50 cube beam splitter | split Focus and Normal powers | - | - | source |
| 16 | Focus | analyzer/return grid | half-bar-offset grid converts shift to power | - | - | source |
| 17 | Focus | return 60 mm lens | focus A/B images onto bicell | 60.0 | 60.0 | source focal / focal spacing |
| 18 | Focus | Focus AFSB bicell | measure Fa and Fb | - | 60.0 | source topology / focal spacing |
| 19 | Normal | fold mirror | bypass analyzer grid | - | - | source topology |
| 20 | Normal | normal 60 mm lens | focus source aperture onto bicell | 60.0 | 60.0 | source focal / focal spacing |
| 21 | Normal | Normal AFSB bicell | measure Na and Nb | - | 60.0 | source topology / focal spacing |

完整机器可读配置见 `results/initial_optical_layout.csv` 和 `results/calculated_starting_point.json`。

## 3. 初始光学计算

资料未给出栅距、实际视差角及 AF Doublet 处方，因此本轮采用可替换的工程初值；按最新要求，物镜直接采用理想透镜：

| 参数 | 当前值 | 类型 |
|---|---:|---|
| LED计算波长 | 490.0 nm | OSRAM LED选型工程值 |
| 投影栅格条数 | 28 | 资料值 |
| 栅距 | 40.0 um | 工程假设 |
| 占空比 | 0.50 | 由合焦时 50% 遮挡建立 |
| 分析栅格偏移 | 10.0 um | 半个条宽 |
| 物镜 NA | 0.40 | 设计输入 |
| 物镜 EFL | 30.0 mm | 设计输入 |
| 晶圆空间 AF NA | 0.40 | 设计输入 |
| AF 瞳面 | 与物镜瞳面重合 | 设计输入 |
| 主动范围内 AF 光瞳切趾 | 无切趾 | 设计输入 |
| 设计对焦线性范围 | +/-20.0 um | 设计输入 |
| 设计对焦精度 | +/-30 nm | 设计输入 |
| AF 大闭环频率 | 100 Hz | 设计输入 |
| 单通道视差角 | 10.0 deg | 工程假设，待瞳面实测 |
| 回程倍率 | 1.000 | 工程假设 |
| 物镜近轴瞳孔半径 f*NA | 12.0000 mm | 计算值 |
| 物镜最大物方半角 | 23.5782 deg | 计算值 |
| 视差主光线归一化瞳高 | 0.4341 | 计算值 |
| A/B 单侧瞳孔偏移 | 5.2898 mm | 计算值 |
| A-B 瞳孔间距 | 10.5796 mm | 计算值 |
| 栅格位移灵敏度 | 0.352654 um/um | 计算值 |
| 首个 NSC 峰位置 | +/-28.356 um | 计算值 |
| 下一零点位置 | +/-56.713 um | 计算值 |

视差关系为：

```text
Δx_A/B = +/- 2 M z tan(theta)
```

其中 `z` 为晶圆离焦，`M` 为回程栅格像倍率，`theta` 为单通道视差角。

### 3.1 理想物镜计算

物镜仅按理想薄透镜处理，不引入真实镜片处方、材料或像差。空气中采用 `f=30 mm、NA=0.4`，因此近轴有效口径为 `D=2fNA=24 mm`、瞳孔半径为 `12 mm`；最大物方半角为 `23.5782 deg`。A/B通道的视差主光线分别位于瞳孔 `+/-5.2898 mm`，归一化瞳高为 `0.4341`，在当前假设下位于有效瞳孔内。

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

当前 `M=1.00`、`p=40.0 um`、`theta=10.0 deg` 的结果为：

| 灵敏度分量 | 当前计算值 |
|---|---:|
| 分析面栅格移动量 / 晶圆离焦 | 0.352654 um/um |
| 30 nm 对应的分析面栅格移动量 | 10.5796 nm |
| 单通道 `F/N` 斜率 | 0.017633 /um |
| 差分 NSC 斜率 | 0.035265 /um |
| 30 nm 对应的 NSC 变化 | 0.00105796 |
| 单个 Focus 通道 30 nm 码值变化 | 11.109 counts |
| A-B 差分 30 nm 码值变化 | 22.217 counts |
| 首个峰值范围 | +/-28.356 um |
| +/-20 um 位于首峰以内 | 是 |

![倍率、NSC 灵敏度与范围分配](results/06_sensitivity_allocation.png)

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
| Normal 码值占 16-bit 满量程 | 32.04% |
| 理想 ADC 量化等效 Z 噪声 | 0.616 nm RMS |
| 14-bit ENOB 等效 Z 噪声 | 2.465 nm RMS |
| 建议传感链预算 | 5.099 nm RMS |
| 四路输入允许的组合噪声 | 2.388 counts RMS/路 |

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
| 光学倍率、栅距和零点标定 | 4.0 nm |
| LED功率波动与PD散粒噪声 | 4.0 nm |
| TIA及后级模拟电路 | 3.0 nm |
| ADC量化与有效位数 | 1.0 nm |
| 100 Hz闭环动态残差 | 6.0 nm |
| 机械、热漂移和振动 | 4.0 nm |
| RSS合计 | 9.695 nm |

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
- 10 us脉冲的最低出光能量：0.917 uJ/通道；
- 对应最低峰值光功率：91.7 mW；加入3 dB功率裕量后建议不低于183.4 mW；
- A/B交替测量频率建议不低于1 ksample/s/通道，即LED脉冲能力不低于2 kpulse/s；
- 脉宽建议5-20 us，上升/下降时间小于1 us；
- 脉冲间功率重复性建议小于0.1% RMS，A/B归一化后的残余比值误差小于1e-4 RMS；
- LED封装不大于1.4 x 1.4 mm，首样必须显微测量真实发光面；
- 需有温度采样、恒流驱动和每通道独立电流标定。冗余优先通过同一芯片的350-700 mA脉冲档实现，不并联第二颗LED、不扩大LES。

### 5.3 5%晶圆反射率光功率预算

本轮采用保守效率：LED收集20%、源光学75%、投影栅格50%、两处分光各50%、Relay单程72%、物镜单程85%、回程Cube分支50%、PD耦合80%。所有效率都要在拆机后替换为实测值。

![5%反射率光功率预算](results/07_optical_power_budget.png)

| 节点 | 479 mW / 350 mA | 约790 mW / 700 mA估算 |
|---|---:|---:|
| 晶圆入射功率 | 6.8707 mW | 11.3316 mW |
| Focus PD功率 | 10.5121 uW | 17.3373 uW |
| Normal PD功率 | 21.0242 uW | 34.6746 uW |
| Focus PD电流 | 3.1536 uA | 5.2012 uA |
| Normal PD电流 | 6.3073 uA | 10.4024 uA |
| 10 us散粒噪声等效Z | 1.750 nm RMS | 1.363 nm RMS |
| 光源功率裕量 | 7.18 dB | 9.35 dB |

这说明OSRAM器件在350 mA即满足4 nm光子噪声预算并保留约7.2 dB余量；若实测光学损耗更大，可在不改变发光面的前提下提高脉冲电流。约790 mW仅由厂家相对光通量曲线估读，最终应以积分球实测值替换。

### 5.4 放大倍率和噪声要求

以479 mW LED、5%反射率、0.30 A/W PD响应度、16-bit/3.3 V ADC，并将Normal通道置于21000 counts为例：

| AFE指标 | 反算要求 |
|---|---:|
| Normal目标电压 | 1.0575 V |
| 所需总跨阻增益 | 167.66 kV/A |
| ADC端允许综合噪声 | 120.26 uV RMS |
| PD输入端允许综合电流噪声 | 0.7173 nA RMS |
| 10 us积分等效噪声带宽 | 50.0 kHz |
| 输入电流噪声密度上限 | 3.208 pA/sqrt(Hz) |
| 5%-100%反射率动态范围 | 20.0:1 |

建议先采用约180 kV/A总增益，例如100 kOhm TIA加1.8倍低噪声后级；实际值应提供可编程增益或LED电流调节。因为反射率从5%到100%变化20倍，固定增益无法同时保证暗晶圆SNR和亮晶圆不饱和，应通过LED电流或PGA提供至少20:1粗调，并把Normal码值维持在约15000-30000 counts。

噪声抑制措施：

1. Focus与Normal同步采样，A/B严格时分；每个亮脉冲前增加相邻暗场采样并数字相减；
2. 10 us盒式积分/同步解调，随后按100 Hz闭环需要进行数字低通，避免让TIA全带宽噪声直接进入NSC；
3. TIA运放目标：输入电流噪声小于1 pA/sqrt(Hz)、电压噪声小于5 nV/sqrt(Hz)、GBW不低于20 MHz；反馈电容按PD 3-5 pF补偿；
4. ADC至少16 bit、实际ENOB不低于14 bit；参考源和ADC驱动噪声计入120.3 uV RMS总预算；
5. PD反向偏置和LED驱动分区供电，模拟地单点汇接；LED大电流脉冲回路远离TIA输入；
6. 用Normal通道做每脉冲归一化，但仍需标定四路增益、偏置、串扰和温漂，使残余NSC噪声低于约1e-4 RMS。

完整计算保存于 `results/component_selection_and_power_budget.json`。

## 6. 自动对焦原理结果

### 6.1 Focus/Normal 信号与 NSC

下图人为加入了随位置变化的晶圆反射率。原始 `Fa/Fb/Na/Nb` 随反射率明显变化，但归一化后的 NSC 与恒定反射率曲线重合，验证了 `Fa/Na - Fb/Nb` 的共模抑制作用。

![静态 NSC 响应](results/02_static_nsc_response.png)

静态扫描数据：`results/static_nsc_response.csv`。

### 6.2 栅格重叠机理

合焦时 A/B 栅格像重合且均被分析栅格遮挡约 50%；晶圆沿 Z 轴离焦后，两通道像向相反方向移动，使一个 Focus 信号增大、另一个减小。

![栅格重叠原理](results/03_grid_overlap_principle.png)

### 6.3 光栅相对平移错位成像

下图把一维重叠关系展开为二维像面条纹。彩色区域是A/B投影光栅像，深灰色区域是固定分析光栅的遮光条；右侧透射图等于两者逐点相乘。`z=-20 um`时A/B分别平移`-7.053/+7.053 um`，`z=+20 um`时方向反转。合焦时两路透射率均为约0.5；离焦后一路亮区增大、另一路减小，因此两个PD获得方向相反的Focus能量变化。

![光栅相对平移错位成像](results/09_grating_relative_shift_imaging.png)

### 6.4 Z 轴闭环跟踪

由于资料只说明控制器为 lead-lag servo、没有给出 SMAC 系数，本轮按补充设计输入采用 `100 Hz` 大闭环频率，并以 `0.6 ms` VCM 一阶滞后建立原理级闭环。红色虚线改为 `+/-30 nm` 设计精度。该结果用于验证信号极性和反馈机制，不用于原机控制器稳定性判定。

![闭环跟踪结果](results/04_closed_loop_tracking.png)

闭环完整时序：`results/closed_loop_trace.csv`。

### 6.5 焦面—光栅—能量动态仿真

动图将整个信号链放在同一时间轴上：晶圆在 `+/-20.0 um` 内运动，同时叠加5%-15%反射率变化和约+/-4%的LED功率波动；A/B像面光栅以相反方向移动，分析栅格把重叠量转换为Focus脉冲能量，Normal能量记录公共功率变化，最终由 `Fa/Na-Fb/Nb` 得到NSC。

```text
x_A = +2 M z tan(theta),  x_B = -2 M z tan(theta)
E_NA = E_N,5% * (rho/0.05) * k_LED
E_NB = E_NA * k_AB
E_FA = E_NA * T_A(x_A),  E_FB = E_NB * T_B(x_B)
NSC = E_FA/E_NA - E_FB/E_NB
```

其中 `T_A/T_B` 由移动后的投影光栅与固定分析光栅逐点相乘并积分得到，因此动图中的Focus能量不是人为绘制的正弦，而是光栅重叠积分的直接结果。

![焦面变化、光栅平移与PD能量动态仿真](results/08_dynamic_focus_grid_energy.gif)

| 动态量 | 本轮结果 |
|---|---:|
| 单通道最大像面光栅平移 | 7.0531 um |
| A/B光栅最大相对分离 | 14.1062 um |
| Focus单脉冲能量范围 | 0.0394-0.4968 nJ |
| Normal单脉冲能量范围 | 0.2133-0.6549 nJ |
| NSC动态范围 | -0.63862 至 0.59035 |

逐帧数据见 `results/dynamic_focus_trace.csv`，汇总指标见 `results/dynamic_focus_metrics.json`。动图中的能量按所选479 mW LED、5%反射率基准和10 us脉冲计算；光栅移动遵循 `dx_A/B=+/-2Mz tan(theta)`。

### 6.6 PPT中的三种对焦模式

`Auto Focus System.pptx` 的画面页21-24把对焦控制分为以下三种模式。三种模式共用同一套A/B光学测量、Normal归一化和NSC信号，区别在于控制器如何把NSC测量转换为Z轴目标。

| 模式 | PPT定义 | 控制行为 | 适用目的 | 当前仿真状态 |
|---|---|---|---|---|
| Conventional Autofocus（常规自动对焦） | 默认模式，跟踪所有形貌 | AF闭环连续跟随检测到的晶圆表面，die和scribe区域均参与Z轴控制 | 通用连续扫描；形貌缓慢且可由闭环带宽跟随时使用 | 已实现，当前100 Hz闭环和动态GIF对应此模式 |
| Active Die Focus（有效芯片区对焦） | scribe为response-limited或focus-freeze区，die为正常/解冻区 | 进入划片道时限制响应或保持进入前焦位，回到die后恢复闭环 | 降低scribe-to-die高度差引起的误跟随与假缺陷 | 尚未实现；需增加空间区域门控、冻结/限速状态和无扰切换 |
| Planar Autofocus（平面对焦） | 跟踪预先选择且由recipe配置的焦平面 | 先用PreMap记录高度，再由映射或拟合平面生成扫描Z目标，不追随局部细形貌 | 保持同一设计层或预选平面，避免被局部结构拉偏 | 尚未实现；需增加PreMap数据、坐标配准、平面/曲面拟合与前馈轨迹 |

原PPT截图不进入报告。下图仅保留三种控制逻辑的概念关系，已去除公司标识、内部页脚、设备照片、界面信息和原始生产数据。

![三种对焦模式脱敏原理图](results/10_af_modes_sanitized.png)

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
| AF硬线性范围 | `+/-20.0 um` | 超出时退出闭环并执行粗调焦/重新捕获 |
| 正常运行捕获裕量 | `+/-16.0 um`，保留20%余量 | 预测轨迹或冻结误差超过该值时降低扫描速度或重新选模式 |
| 稳态对焦残差 | `+/-30 nm` | 超标时模式选择只能解决干扰来源，仍需继续整定闭环、噪声和标定 |
| 常规AF可跟随形貌频率 | `f_topo = v_scan/L_topo <= 30 Hz` | 高于约0.3倍闭环带宽时，优先降速、用Active Die屏蔽边界，或用Planar前馈 |
| 常规AF建议Z命令速度 | `v_z = v_scan*abs(dz/dx) <= 4000 um/s` | 超过执行器假设上限50%时保留不足；硬上限为 `8000 um/s` |
| Active Die边界保护带 | `>= AF光斑沿扫描方向半宽 + 坐标配准误差 + 时序延迟对应距离` | 保护带不足时不要冻结，避免光斑跨界造成错误状态切换 |
| Active Die冻结裕量 | `abs(v_drift)*t_freeze + e_entry + e_reg < 16.0 um` | 不满足时改用限速跟踪、缩短冻结区或重新捕获 |
| Planar综合不确定度 | `sqrt(sigma_map^2 + sigma_reg^2 + sigma_drift^2) <= 30 nm` | 不满足时PreMap不能单独保证精度，应增加在线慢校正或改用常规/Active Die模式 |
| Planar全轨迹范围 | `abs(z_premap + z_offset - z_nominal) <= 16.0 um` | 超出时先做粗调焦或分区建图 |

推荐按以下顺序判定：

1. 先检查Normal信号、饱和、NSC有效性和`+/-20 um`捕获范围；任一失败时进入失焦处理，不进行模式选择。
2. 若检测目标明确为预选平面，并且PreMap重复性、配准和漂移的合成误差满足预算，选择Planar Autofocus。
3. 否则，若die/scribe区域可靠且常规AF在scribe处产生超限Z命令、残差或假缺陷，选择Active Die Focus。
4. 其余情况采用Conventional Autofocus。运行中若形貌频率或Z速度超过建议裕量，应降低扫描速度或重新评估模式。
5. 最后叠加Focus Offset，并再次检查完整Z轨迹是否仍位于建议捕获范围内。

机器可读判据保存于 `results/afs_mode_selection_criteria.json`。

## 7. 验证状态

- NSC 在 `z=0` 处过零：通过。
- 合焦附近 NSC 为奇对称：通过。
- Normal 归一化消除模拟反射率变化：通过。
- 100 Hz 闭环 RMS 小于开环 RMS：通过。
- RMS 达到 +/-30 nm 设计精度：未通过，需以实测控制器和扰动谱继续整定。
- 峰值残差达到 +/-30 nm 设计精度：未通过，需以实测控制器和扰动谱继续整定。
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
