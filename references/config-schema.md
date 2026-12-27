# 配置字段说明（config schema）

所有 JSON 都是 UTF-8（带不带 BOM 均可，Rhino 脚本用 `utf-8` 读取；建议不带 BOM）。路径一律用正斜杠 `/` 或双反斜杠 `\\`。`<work>` 必须为纯 ASCII 目录。

---

## 0. 盘点配置（`inv.json`，`rhino_inventory.py`）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `work_dir` | string | 是 | ASCII 工作目录；写 `inventory.json`、`inventory_summary.txt`、`inventory_report.json`、`rhino_inventory_log.txt`、`rhino_inventory_done.txt` |

---

## 1. 分区配置（`zones.json`，`rhino_zone.py`）

### 顶层

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `work_dir` | string | — | ASCII 工作目录（必填） |
| `source_3dm` | string | — | 未被修改的源副本路径（必填）；`verify_3dm` 用它对照 |
| `out_3dm_name` | string | `zones_out.3dm` | 输出文件（位于 `work_dir`） |
| `export_glb` | bool | `true` | 是否导出 GLB |
| `glb_name` | string | `model.glb` | GLB 文件名（位于 `work_dir`） |
| `strict` | bool | `true` | `true` 时任何未匹配/冲突/数量不符都在改文档前中止；`false` 时未匹配对象留在原图层并继续 |
| `current_layer` | string | — | 完成后设为当前图层的 key（如 `R01`） |
| `hidden_reference` | object | 见下 | 隐藏参考层设置 |
| `layers[]` | array | — | 图层定义，按顺序创建；父图层必须在子图层之前 |
| `_comment` | string | — | 任意注释，脚本忽略 |

### `hidden_reference`

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `key` | string | `99` | 图例/报告中的编号 |
| `name` | string | `99 hidden reference` | Rhino 图层名 |
| `hex` | string | `#8C8C8C` | 图层显示色 |
| `visible` | bool | `false` | 最终是否可见（必须 false 才算通过校验） |
| `locked` | bool | `true` | 最终是否锁定 |
| `note` | string | — | 图例说明 |

源文件里所有原始隐藏对象（`IsHidden` 或 `Attributes.Mode == Hidden`）都会移到这一层、保持隐藏、材质来源 `MaterialFromLayer`。

### `layers[]` 每一项

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `key` | string | 分区编号（`R01`/`S01`/`P1`…）；材质名默认 `M-<key> <…>`，也是 `look.json` 的材质键 |
| `name` | string | Rhino 图层名（建议以 key 开头，如 `R01 主壳体｜磨砂暖白`）；带 `match` 的图层名用于图例 |
| `parent` | string \| null | 父图层 key；`null`/省略 = 顶层 |
| `hex` | string | 图层/对象显示色 `#RRGGBB` |
| `expect` | int | 期望匹配对象数；不符则中止。首次可省略 |
| `legend_name` | string | 图例里的显示名（默认用 `name`） |
| `legend_group` | string | 仅父图层用：图例分节标题前缀 |
| `note` | string | 图例里的材质/作用说明 |
| `match` | object | 匹配规则（见下）。**没有 `match` 的图层是父图层/纯分组层，不建材质、不匹配对象** |
| `material` | object | Rhino 基础渲染材质：`name`（默认 `M-<key> <name 去掉 key>`）、`diffuse`（默认取 `hex`）、`metallic`(0.0)、`roughness`(0.5)、`specular`(0.5)、`opacity`(1.0)、`emission`([r,g,b] 0–1) |

### `match` 规则

多类条件之间是 **OR**（满足任一类即命中）；同一类数组内也是 OR；结果去重。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `ids` | string[] | 完整 GUID 或去掉连字符后的 ≥8 位唯一前缀；找不到或前缀不唯一会报错 |
| `layer_indices` | int[] | 原图层索引（来自 `inventory.json`） |
| `layer_names_contains` | string[] | 原图层 `FullPath` 包含任一子串（不区分大小写） |
| `name_contains` | string[] | 对象名包含任一子串（不区分大小写） |
| `name_regex` | string[] | 对象名正则（`re.search`，不区分大小写） |

规则只作用于**可见对象**。同一可见对象被两个分区命中 → 报错并中止。

### 产物

- `zones_out.3dm`（`work_dir`）、`model.glb`、`report.json`（`ok`、`verify`、`zones`、`layers`、`glb`、`hidden_reference`、`counts`）、`rhino_zone_log.txt`、`rhino_zone_done.txt`（`OK` / `ERR: …`）。

---

## 2. 视图配置（`views.json`，`rhino_view.py`）

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `work_dir` | string | — | ASCII 工作目录（必填） |
| `source_3dm` | string | — | 源副本，用于校验 |
| `out_3dm_name` | string | `views_out.3dm` | 保存主视角后的输出（`work_dir`） |
| `zones_config` | string | — | `zones.json` 路径（相对 `views.json` 所在目录或绝对），用于校验分区计数 |
| `final_3dm` | string | — | 可选：校验通过后把最终 `.3dm` 复制到此路径（允许中文） |
| `save_view` | bool | `true` | 是否保存 `hero` 视图并写 `views_out.3dm` |
| `verify` | bool | `true` | 是否对照 `source_3dm` 校验 |
| `previews[]` | array | `[]` | 视口截图列表 |
| `hero` | object | — | 主视角设置（`save_view` 为 true 时必填） |

`previews[]` 每项：

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `name` | string | — | 输出文件名（不含扩展名，写到 `work_dir/<name>.png`） |
| `out` | string | — | 交付路径：截图后复制到此（允许中文；自动建目录） |
| `display_mode` | string | `Shaded` | Rhino 显示模式名，如 `Shaded`、`Rendered`（用 `FindByName` 精确匹配） |
| `camera` | [x,y,z] | — | 相机位置（Rhino 模型单位） |
| `target` | [x,y,z] | — | 相机目标点 |
| `lens` | number | `45` | 35mm 焦距 |
| `width` / `height` | int | `1600` / `800` | 截图尺寸 |
| `settle` | number | `0.8` | 切视图后等待秒数（让显示管线刷新完） |
| `grid` / `axes` | bool | `false` | 是否显示网格 / 坐标轴 |

`hero`：同上的 `display_mode`/`camera`/`target`/`lens`/`grid`/`axes`，外加 `current_layer_key`（设为当前图层的 key 或图层名前缀）。

产物：`<work>/<name>.png`（+ `out` 副本）、`views_out.3dm`（+ `final_3dm` 副本）、`views_report.json`（`ok`、`previews[]`、`saved_view`、`verify`、`saved_views_in_file`、`final_3dm`）、`rhino_view_log.txt`、`rhino_view_done.txt`。

---

## 3. 场景配置（`look.json`，`blender_build.py`）

> 所有坐标/尺寸单位是 Blender 米，且是**产品摆放之后**的世界坐标。`glb`/`blend` 相对路径相对 `work_dir`。

### 顶层

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `work_dir` | string | — | ASCII 工作目录（必填） |
| `glb` | string | `model.glb` | `rhino_zone.py` 导出的 GLB |
| `blend` | string | `scene.blend` | 保存的 `.blend` |
| `output_png` | string | `render.png` | 相对路径会写成 `//render.png`（相对 `.blend`） |
| `product` | object | `{}` | 产品摆放，见下 |
| `nudges[]` | array | `[]` | 按材质前缀微调对象位置（仅 Blender，不改源几何） |
| `materials` | object | `{}` | 材质配方，键为 zone key（`R01`）或 `M-R01` |
| `studio` | object | `{}` | 暖色桌面场景开关与参数 |
| `lights` | object | `{}` | 内部点光 / LED 点光参数 |
| `camera` | object | `{}` | 主相机 |
| `world` | object | `{}` | 世界背景色与强度 |
| `render` | object | `{}` | Cycles / 色彩管理 / 输出 |

### `product`

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `fit_height` | number | — | 给出时把产品最高-最低 Z 缩放到该值（米）；优先于 `scale` |
| `center_xy` | [x,y] | `[0,0]` | 产品包围盒 XY 中心放到此处 |
| `bottom_z` | number | `0` | 产品最低点放到此高度 |
| `scale` | number | `1.0` | 无 `fit_height` 时的统一缩放 |
| `offset` | [x,y,z] | `[0,0,0]` | 无 `fit_height` 时的平移 |
| `rot_z_deg` | number | `0` | 绕 Z 旋转 |

### `nudges[]`

`{ "material": "M-R03", "translate": [dx,dy,dz], "min_polys": 8, "min_world_z": ..., "max_world_z": ... }`：命中拥有该材质前缀（`material.name.split(' ')[0] == prefix`）的网格对象，可选按面数下限、世界 Z 范围过滤，然后左乘平移矩阵。

### `materials.<key>`

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `base` | string \| array | `#CCCCCC` | `#RRGGBB`（sRGB→线性）或 `[r,g,b]`；分量 >1 视为 0–255 的 sRGB |
| `metallic` | number | `0.0` | 金属度 |
| `roughness` | number | `0.4` | 粗糙度 |
| `ior` | number | `1.45` | 折射率 |
| `transmission` | number | `0.0` | 透射权重 |
| `sss` | number | `0.0` | 次表面权重；>0 时写 `Subsurface Radius`/`Scale`/`Anisotropy` |
| `sss_radius` | [r,g,b] | `[1.0,0.75,0.55]` | 次表面散射半径（无量纲比例） |
| `sss_scale` | number | `0.01` | 次表面散射尺度（米） |
| `subsurface_anisotropy` | number | `0.0` | 次表面各向异性 |
| `coat` / `coat_rough` | number | `0.0` / `0.08` | 清漆层权重 / 粗糙度 |
| `sheen` | number | `0.0` | 丝光权重 |
| `anisotropic` | number | `0.0` | 各向异性（拉丝金属用） |
| `spec` | number | `0.5` | `Specular IOR Level` |
| `alpha` | number | `1.0` | 透明度 |
| `emission` | string \| array | — | 自发光颜色（给出才写 Emission） |
| `emission_strength` | number | `0.0` | 自发光强度 |
| `bump` | object | — | `{scale:45, strength:0.12, distance:0.0006, rough_var:0.05, detail:3.0}`：噪波凹凸 + 粗糙度扰动（按对象坐标） |
| `glow` | object | — | `{z0:0.03, z1:0.09, color:[1.0,0.34,0.055], strength:2.2, power:1.5}`：世界 Z 从 `z0`（强）到 `z1`（0）的暖色内透光渐变，接入 Emission Color，强度即 `strength` |

### `studio`

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `enabled` | bool | `true` | `false` = 只留产品或环境（仍会建隐藏的备用背景板） |
| `table` | bool | `true` | 木纹桌面 |
| `table_tint` / `table_rough` / `table_size` / `table_z` / `table_rot_deg` | number | `1.0` / `0.40` / `7.0` / `-0.0006` / `64` | 桌面材质与摆放 |
| `wall_window` | bool | `true` | 墙 + 自发光窗（`SCN_WallPlane`、`SCN_WindowGlow`） |
| `window_strength` | number | `2.2` | 窗发光强度 |
| `curtains` / `curtain_strips` | bool / int | `true` / `5` | 纱帘与条数（`PROP_Curtain*`） |
| `props` | bool | `true` | 托盘茶杯、书、绿植等虚化道具（`PROP_*`，不含 Curtain/Mist） |
| `mist` | bool \| object | `true` | 雾气条带（`PROP_Mist*`）；object 时 `outlet: [x,y,z]` 为出雾口位置（默认 `[0,0,0.0915]`） |

### `lights`

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `inner` | object \| false | `{radius:0.072, z:0.050, power:0.16, center_power:0.22, color:[1.0,0.46,0.16]}` | 6 颗环形 + 1 颗中心暖色点光（`LIGHT_Inner*`、`LIGHT_InnerCenter`），模拟内部灯光从缝隙透出；`false` 关闭 |
| `led` | [x,y,z] \| false | `[0.06908, 0.0, 0.017388]` | LED 点光位置（`LIGHT_LED`）；`false` 关闭 |
| `led_power` / `led_color` / `led_radius` | number / [r,g,b] / number | `0.022` / `[1.0,0.46,0.10]` / `0.004` | LED 点光功率 / 颜色 / 半径 |

固定灯光：`LIGHT_KeyWindow`(窗光主光 10W)、`LIGHT_LeftRim`(4.8W)、`LIGHT_FrontFill`(2.2W)、`LIGHT_TopSoft`(3.0W)、`LIGHT_BackRim`(5.0W)。

### `camera`

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `target` | [x,y,z] | `[0,0,0.05]` | 瞄准点，也是 `FOCUS_Target` 空物体位置（景深对焦） |
| `az` / `el` | number | `14` / `17` | 方位角（度，从 +X 向 −Y）/ 仰角（度） |
| `dist` | number | `0.455` | 相机到目标距离（米） |
| `lens` / `sensor_width` | number | `55` / `36` | 焦距 / 传感器宽 |
| `dof` / `fstop` | bool / number | `true` / `13.0` | 景深开关 / 光圈 |

相机位置：`loc = (d·cos(el)·cos(az), −d·cos(el)·sin(az), tz + d·sin(el))`。

### `world` / `render`

- `world`: `color`（线性 RGB，默认 `[0.78,0.68,0.56]`）、`strength`（默认 `0.22`）。
- `render`: `engine`(CYCLES)、`device`(GPU)、`compute`(OPTIX)、`samples`(192)、`adaptive_threshold`(0.012)、`denoise`(true)、`denoiser`(OPTIX)、`max_bounces`(10)、`diffuse_bounces`(4)、`glossy_bounces`(5)、`transmission_bounces`(8)、`transparent_max_bounces`(12)、`volume_bounces`(0)、`caustics_refractive`(false)、`resolution`([1536,1536])、`film_transparent`(false)、`color_mode`(RGB)、`color_depth`(8)、`view_transform`(AgX)、`look`(AgX - Punchy)、`exposure`(-0.12)、`gamma`(1.0)。
- GPU 设置失败或未找到设备时自动回退 CPU（日志会提示）。

产物：`scene.blend`、`blender_build_report.json`、`blender_build_log.txt`。

---

## 4. 机位配置（`shots.json`，`blender_shots.py`）

`output_dir`/`preview_dir`/`archive_dir`/`report` 的相对路径相对 **`shots.json` 所在目录**；`work_dir` 不参与。

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `output_dir` | string | `out` | 终图目录（`--final`） |
| `preview_dir` | string | `preview` | 预览目录（`--preview`） |
| `archive_dir` | string | — | 终图额外复制一份的目录（可选） |
| `report` | string | `shots_report.json` | 报告路径 |
| `default_target` | [x,y,z] | `[0,0,0.048]` | 未指定 `target` 的机位用它 |
| `preview` | object | `{res:512, samples:24, threshold:0.04}` | 预览画质 |
| `final` | object | `{res:1536, samples:192, threshold:0.012}` | 终渲画质 |
| `shots[]` | array | — | 机位列表 |

`shots[]` 每项：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `file` | string | 输出文件名（建议带序号，如 `02_front_low.png`） |
| `use_hero` | bool | `true` 时复用保存的主相机（忽略下面机位字段） |
| `az` / `el` / `dist` / `lens` | number | 机位；非 `use_hero` 时必填 |
| `target` | [x,y,z] | 可选，默认 `default_target` |
| `fstop` | number | 可选，覆盖本张的光圈（每张开始会重置为 hero 的 fstop） |
| `hide_env` | string[] | 需隐藏的环境组：`wall_window`、`curtains`、`props`、`mist` 或任意对象名 |
| `backdrop` | bool \| object | `true` 或 `{radius:2.4, zcenter:1.05, target:[0,0,0.048]}`：把 `SCN_ShotBackdrop` 摆到镜头对侧并显示 |

环境组包含的对象：
- `wall_window` → `SCN_WallPlane`、`SCN_WindowGlow`
- `curtains` → `PROP_Curtain*`
- `mist` → `PROP_Mist*`
- `props` → `PROP_*`（排除 Curtain / Mist）
- 其它字符串 → 同名对象（存在才生效）

产物：`preview_dir|output_dir/<file>`、`report`（`ok`、`mode`、`resolution`、`samples`、`elapsed`、`results[]`）。每张渲染后恢复相机、fstop、隐藏状态、分辨率、采样、输出路径。

---

## 5. 图例 JSON（`legend_data.json`，`make_legend_data.py` 生成 / `make_legend.ps1` 读取）

```json
{
  "title": "主标题",
  "subtitle": "副标题（1–2 行）",
  "subtitle_lines": 2,
  "width": 1760,
  "headers": ["色块", "编号", "分区 / 图层名称", "HEX", "对象数", "材质定位与渲染表现"],
  "sections": [
    { "title": "一、外观渲染分区（R01–R13）· 共 74 个对象", "rows": [["#F3E9D7", "R01", "花瓣外壳｜磨砂半透", "14", "说明文字"]] }
  ],
  "footer": "底部说明（自动换行）"
}
```

- `width` 可选，默认 1760px；`subtitle_lines` 可选，副标题占 2 行时设 `2`（高度 +22）。
- 布局：标题 40px、副标题 17px、分节条 19px 粗体、列头 16px、行高 44px、列位置固定（色块 x=56，编号 164，名称 238，HEX 630，数量 780，说明 868）。
- 高度：`H = 132 + 节数×86 + 行数×44 + 124 (+ 22×subtitle_lines)`。

`make_legend_data.py` 规则：`zones.json` 中被引用为 `parent` 的层各成一分节（标题用父层的 `legend_group`/`name`），无父层的分区合成一节，`hidden_reference` 单独一节；对象数取 `report.json.verify.zone_counts[key]`，缺省用 `expect`。可直接手改生成的 JSON 再交给 `make_legend.ps1`。

---

## 6. 报告 JSON 速查

| 文件 | 关键字段 |
| --- | --- |
| `inventory.json` | `object_count`、`visible_count`、`hidden_count`、`layer_count`、`render_materials[]`、`views[]`、`layers[]`、`objects[]`（`id`、`short_id`、`name`、`type`、`layer_index`、`layer`、`hidden`、`mode`、`material_source`、`render_material`、`bbox_min/max`） |
| `report.json`（rhino_zone） | `ok`、`error`、`zones{key:count}`、`counts`、`glb{ok,bytes,seconds}`、`hidden_reference{key,layer,objects}`、`verify{ok,checks,problems,layers[]}` |
| `views_report.json` | `ok`、`previews[]{name,ok,bytes,copied_to}`、`saved_view`、`saved_views_in_file[]`、`final_3dm`、`verify` |
| `blender_build_report.json` | `ok`、`product_bbox`、`output_png`、`objects`、`lights`、`product_materials[]`、`recipe_keys[]`、`camera{name,location,lens,target}` |
| `shots_report.json` | `ok`、`mode`、`resolution`、`samples`、`elapsed`、`results[]{file,path,ok,seconds,bytes,camera,backdrop,archived_to}` |
