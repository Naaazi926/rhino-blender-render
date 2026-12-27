# 材质配方速查（material cookbook）

`look.json` 的 `materials.<key>` 配方会**清空并重建**导入材质（`ShaderNodeBsdfPrincipled`）。下面给出经过验证的起始值与调参思路；具体数值以实际预览图为准。

颜色写法：`#RRGGBB`（按 sRGB 解释并转线性）或 `[r,g,b]`（最大分量 ≤1 当线性值，>1 当 0–255 sRGB）。自发光、内透光渐变用 `[r,g,b]` 线性值。

## 1. 塑料 / 外壳类

| 目标质感 | 起始配方 | 调参思路 |
| --- | --- | --- |
| 哑光暖白壳体 | `roughness 0.52–0.62`, `spec 0.45`, `coat 0` + `bump{scale 70, strength 0.08, distance 0.0002, rough_var 0.04}` | 太亮像陶瓷 → 降 `spec`、升 `roughness`；太灰 → 提亮 `base` |
| 缎面暖白（按键/面盖） | `roughness 0.26–0.30`, `coat 0.5–0.6`, `coat_rough 0.06`, `sss 0.06–0.10`, `sss_scale 0.004` | 清漆层给高光但保留下层柔光；`sss` 过高会发蜡 |
| 珍珠白按键 / 高光件 | `base #EEE5D6`, `roughness 0.28`, `coat 0.5`, `coat_rough 0.06` + 微 `bump` | 按键小，`sss` 让边缘不死黑；`coat_rough` 保持 < 0.1 避免高光发散 |
| 磨砂半透外壳（花瓣/灯罩） | `base #F3E9D7`, `roughness 0.42`, `ior 1.46`, `transmission 0.55`, `sss 0.25`, `sss_radius [1.0,0.62,0.36]`, `sss_scale 0.012`, `coat 0.15`, `coat_rough 0.18`, `bump{scale 52, strength 0.10, distance 0.0004, rough_var 0.06}` | 透射 > 0.6 容易漏出内部噪点，需配合 `transmission_bounces ≥ 8`；半透件内部的“暖光透出”用 `glow`（见 §2）而不是提高全局 `sss` |

## 2. 内部暖光：`glow` 与内部点光

- `glow` 按**世界 Z** 做渐变：`z0` 最强 → `z1` 归零，`power` 次方压暗过渡。
  ```json
  "glow": { "z0": 0.028, "z1": 0.088, "color": [1.0, 0.34, 0.055], "strength": 2.2, "power": 1.5 }
  ```
  `z0/z1` 用 `blender_build_log.txt` 里的 `product world bbox` 来定：`z0` 略高于底、`z1` 取产品中上部。强度 1.5–3.0；太高整片发橙、失去磨砂象牙白底色。
- `lights.inner`（6 颗环形 + 1 颗中心暖色点光，默认 `radius 0.072, z 0.050, power 0.16, center_power 0.22, color [1.0,0.46,0.16]`）负责把内部缝隙、导光棱照亮；点光功率单位为瓦，0.1–0.3 即可，太高会从缝隙漏出硬光斑。
- 内棱/导光条（如 `R02`）：暖琥珀底色 `#F2C17D` + 微自发光（`emission` 同色系、`emission_strength 0.6–1.5`）+ 略带粗糙金属或半透；作用是在花瓣之间形成亮缝。
- 内部结构件（`S*`）：深灰金属 `metallic 0.6–0.75, roughness 0.35–0.45`，可加少量 `emission_strength 0.2–0.5` 模拟腔内反光。

## 3. 金属类

| 目标质感 | 起始配方 | 调参思路 |
| --- | --- | --- |
| 缎面香槟金（顶盘面板） | `base #B6A58D`, `metallic 0.90`, `roughness 0.35–0.38`, `anisotropic 0.5`, `coat 0.08` | 金黄色感不足 → 基色向暖黄偏（或提亮）；发黑 → 降 `roughness` 或加 `coat` |
| 金属托盘 / 外沿 | `base #9C8B76`, `metallic 0.9`, `roughness 0.30–0.34` | 比面板更亮更光滑以反出环境光 |
| 暗古铜压圈 / 暗缝 | `base #6E6458`, `metallic 0.85`, `roughness 0.42`, `coat 0` | 压暗、消高光，用于“压住面板”的暗缝层次 |
| 深古铜（出雾口） | `base #5B5149`, `metallic 0.8`, `roughness 0.5`, `bump{scale 120, strength 0.15, distance 0.0002}` | 中心可加小 `bump` 模拟微孔；注意与雾气、背景的明度对比 |
| 枪灰金属（格栅/接口/USB） | `base #5C5D61`, `metallic 0.85`, `roughness 0.38–0.45` | 不能太黑（会和背景糊在一起），靠 `LIGHT_BackRim`/`LeftRim` 拉出轮廓 |
| 金属按键饰圈 | `base #8A7B68`, `metallic 0.9`, `roughness 0.3` | 面积小，可略提亮帮助识别 |

金属的观感 80% 取决于环境与灯光：先确认 `studio.wall_window:true`、`LIGHT_KeyWindow` 和 `world.strength` 正常，再微调基色/粗糙度。

## 4. 自发光件（LED / 指示图标）

```json
"R11": { "base": "#FFD76A", "roughness": 0.25, "emission": "#FFB44D", "emission_strength": 5.0 }
```

- 自发光 `emission_strength` 3–8：预览图里应明显亮于周围但不整片溢出（AgX 会压高光，Punchy 会提对比）。
- 配合 `lights.led` 点光（功率 0.015–0.03，颜色 `[1.0,0.46,0.10]`，半径 0.003–0.005）让图标周围有柔和溢光；先把 `led` 放到图标实际世界坐标（见 `inventory.json` 的包围盒 / `blender_build.py` 日志 / 探针脚本）。
- 若只有部分对象是发光件，用 `nudges` 以外的规则无法分材质时，拆成独立 zone，或用 `nudges` 把发光体前移 1–1.5 mm 避免被外壳挡住。

## 5. 场景材质（`blender_build.py` 内置，无 JSON 配方）

| 名称 | 构造 | 说明 |
| --- | --- | --- |
| `SCN_TableWood` | `Noise`（拉伸 0.22×6.5）+ 4 段棕色 ramp + `Wave` 波纹（×0.72–1.12 相乘）+ 细噪波凹凸 + 粗糙度 0.32–0.49 变化；`Specular IOR Level 0.42`、`Coat 0.06` | 参数由 `studio.table_tint/table_rough` 控制；想更冷/更灰就调低 `table_tint` 或改色 ramp |
| `SCN_Wall` | 暖米色扩散 `(0.69,0.58,0.46)` 粗糙 0.9 | 平面 7×4 m，位于 `(-1.72, 0.92, 0.9)`，绕 Z 64° |
| `SCN_Window` | `Emission`，颜色由拉伸噪波经 ramp 产生暖光斑（0.55,0.40,0.26 → 1.0,0.84,0.62），强度 `window_strength` 2.2 | 发光窗 1.5×2.2 m，位于 `(-1.93,-0.10,0.95)` |
| `SCN_Sheer` | `Transparent` 与 `Diffuse + Emission 0.55` 以 Fac 0.42 混合 | 5 条纱帘（`curtain_strips`），每条 0.16×2.15 m |
| `SCN_BackdropMat` / `SCN_ShotBackdrop` | 暖棕到暖米色 4 段渐变 `Emission` 强度 0.8 的 8×6 m 平面，默认 `hide_render=True` | 背对窗户的机位用 `backdrop:true` 显示，脚本按机位方位角自动摆到镜头对面 |
| `SCN_MistA/B` | `Transparent` 与（`Translucent` + `Emission`）混合，混合系数由 Generated Y（中间亮两端暗）和 Z（下 0.3 亮、0.7 渐暗、1 归零）相乘 | 3 条雾气条带 `PROP_Mist1-3`，从 `studio.mist.outlet` 向上升起 0.07–0.115 m，不投影；`SCN_MistA` 更强（1.35/0.44）用于最近一条 |
| 道具组 | `PROP_Ceramic`（暖白釉 0.28 + coat 0.4）、`PROP_Coffee`、`PROP_TrayWood`（tint 0.72）、书封/书页、`PROP_Pot/Soil/Stem/Leaf`（叶片 `transmission 0.15, sheen 0.2`） | 位于产品后方/侧后，靠大光圈虚化成光斑；不需要时 `studio.props:false` |

## 6. 常见调参顺序（省时间）

1. **构图先对**：`product` 摆放、`camera.dist/lens/target`；这时材质用默认也能看出比例。
2. **灯光后调**：主光/轮廓/补光比例 + `world.strength`；先让金属件有反射、白件不过曝。
3. **基色与粗糙度**：对照目标参考图调 `base/roughness/metallic`。
4. **特殊层**：磨砂半透的 `transmission/sss/glow`、发光件的 `emission_strength`、内部点光。
5. **细节**：`bump`、`coat`、`anisotropic`、道具与雾气。
6. **渲染设置**：`exposure`（-0.3–0.1）、`look`（AgX - Punchy / AgX - Medium High Contrast）、采样与降噪。

用 MCP 调参时，一次只改一两个参数，改完用 `blender_mcp.py` 只重渲一个低分辨率小图或局部区域（`render.region` + 裁剪框）观察，确认后把最终数值写回 `look.json` 再整体重建一次。
