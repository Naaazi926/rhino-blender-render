---
name: rhino-blender-render
description: "Rhino 分区配色 + Blender Cycles 产品渲染流水线：给 Rhino 模型按渲染分区整理图层并用同一套色板配色（保留原始隐藏对象）→ 导出 GLB → 在 Blender 里按分区重建 PBR 材质、搭建暖光桌面场景、布光设相机 → 先低采样预览再多角度出终图，并自动生成分区配色图例与说明文档。当用户提到 Rhino 分区配色、渲染分层/分区、Blender 产品渲染、效果图、多角度出图、配色图例，或想复用已跑通的香薰机渲染流水线时使用。"
---

# Rhino → Blender 渲染流水线

把「Rhino 模型 → 分区配色 `.3dm` → Blender 场景 `.blend` → 终图 / 多角度图 / 图例」做成一条由 3 份 JSON 配置驱动的可复用流水线：

```
zones.json   →  rhino_zone.py     →  zones_out.3dm + model.glb + report.json
views.json   →  rhino_view.py     →  预览 PNG + views_out.3dm（保存主视角）
look.json    →  blender_build.py  →  scene.blend（材质 / 场景 / 灯光 / 相机 / Cycles）
shots.json   →  blender_shots.py  →  preview/*.png（512px 低采样）→ 终图 *.png
legend       →  make_legend_data.py + make_legend.ps1 → 分区配色图例.png
```

核心原则：**源文件只读、派生文件另存；几何不动、只动属性；先配置后执行；先预览后终渲。**

## 何时使用

- 用户要求给 Rhino 模型「分区 / 分层配色」「按渲染材质整理图层」「保留隐藏对象」。
- 用户要求把 Rhino 模型放到 Blender 做产品渲染（Cycles）、搭场景、布光、出效果图、出多角度图。
- 用户要求生成「分区配色图例」「配色说明」等交付文档。
- 用户要复用/修改这条流水线（脚本在 `scripts/`，配置样例在 `templates/`）。

不适用：纯建筑可视化大场景、动画、非 Rhino 来源的模型（可以只用 `blender_build.py` + `blender_shots.py`，但需自备 GLB 和材质命名）。

## 环境要求

| 组件 | 要求 | 说明 |
| --- | --- | --- |
| Rhino | 9.x（Windows，已激活） | 脚本用 `Rhino.exe /nosplash /notemplate /runscript=...` 无头运行；`rhino_zone.py` 用到 `FileGltf.Write` 导出 GLB |
| Blender | 5.x（本流水线在 5.3 验证） | `Principled BSDF` 输入名、AgX 色彩管理、OptiX 降噪按 5.x 编写 |
| Python | 系统 Python 3 或 Blender 自带 Python | 仅用于驱动脚本（`run_rhino_job.py` / `blender_mcp.py` / `make_legend_data.py`），不参与 Rhino/Blender 内部执行 |
| PowerShell | Windows PowerShell 5+ | `make_legend.ps1` 用 GDI+ 画图例 |
| 可选 | BlenderMCP 插件（127.0.0.1:9876） | 只在交互式 look-dev 时用；批处理不需要 |

> 路径必须用**纯 ASCII 工作目录**（如 `C:/rbr_work/<project>`）放中间产物；中文路径只放在配置的 `out` / `out_*` 交付字段里，由驱动脚本或 Rhino/Blender 自己写。详见 `references/gotchas.md`。

## 快速开始

1. 把原始 `.3dm` 复制到 ASCII 工作目录，**永不覆盖原件**：
   `copy "源文件.3dm" C:\rbr_work\demo\source_copy.3dm`
2. `python scripts/run_rhino_job.py --script scripts/rhino_inventory.py --config C:/rbr_work/demo/inv.json --open C:/rbr_work/demo/source_copy.3dm`
   读取 `inventory_summary.txt`，按图层 / 名称 / 包围盒把可见对象归到各分区。
3. 参照 `templates/zones.example.json` 写 `C:/rbr_work/demo/zones.json`（先填 `match` 和 `expect`，材质参数可后调）。
4. 跑分区配色并导出 GLB：
   `python scripts/run_rhino_job.py --script scripts/rhino_zone.py --config C:/rbr_work/demo/zones.json --open C:/rbr_work/demo/source_copy.3dm`
   必须看到 `verify ok=True`、`geometry CRC diffs=0`、`hidden still hidden=N`。
5. （可选）写 `views.json`，跑 `rhino_view.py` 得到预览 PNG 并保存主视角 `.3dm`。
6. 参照 `templates/look.example.json` 写 `look.json`，构建 Blender 场景：
   `blender -b --factory-startup -P scripts/blender_build.py -- C:/rbr_work/demo/look.json`
   （交互式调材质时改为在开着 BlenderMCP 的 Blender 里 `python scripts/blender_mcp.py run scripts/blender_build.py C:/rbr_work/demo/look.json`，之后用 `blender_mcp.py code <片段.py>` 快速试参数。）
7. 参照 `templates/shots.example.json` 写 `shots.json`。先预览：
   `blender -b C:/rbr_work/demo/scene.blend -P scripts/blender_shots.py -- C:/rbr_work/demo/shots.json --preview`
   检查 `--preview` 输出的 512px 小图与 `shots_report.json`，确认角度差异明显、没有穿帮后再终渲：
   `blender -b C:/rbr_work/demo/scene.blend -P scripts/blender_shots.py -- C:/rbr_work/demo/shots.json --final`
8. 生成图例与文档：
   `python scripts/make_legend_data.py --zones C:/rbr_work/demo/zones.json --report C:/rbr_work/demo/report.json --out C:/rbr_work/demo/legend_data.json --title "…" --subtitle "…" --footer "…"`
   `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/make_legend.ps1 -DataPath C:/rbr_work/demo/legend_data.json -OutPath "…/分区配色图例.png"`

## 各阶段要点

### 1. 盘点（`rhino_inventory.py`）
只读。输出 `inventory.json` / `inventory_summary.txt`：对象 id、短 id、名称、类型、原图层、是否隐藏、渲染材质、包围盒。先看这份摘要再写分区规则，不要凭空猜对象。

### 2. 分区配色（`rhino_zone.py`）
- 匹配规则（`match` 内多条件是 **OR**，各条件内部是 AND/集合）：`ids`（完整 GUID 或 ≥8 位唯一前缀）、`layer_indices`、`layer_names_contains`、`name_contains`、`name_regex`。
- 先全量匹配再改文档：有可见对象没匹配到、或同一对象命中两个分区、或命中数与 `expect` 不符 → 直接中止，不写坏文件。
- 每个分区建一层（可带 `parent` 父图层），每层一个基础渲染材质 `M-<key> <名称>` 并赋给可见对象（对象级材质 `MaterialFromObject`）；原始隐藏对象统一移到隐藏参考层（默认 `99`，图层隐藏+锁定，`MaterialFromLayer`）。
- 删掉清空后的旧图层；保存 `zones_out.3dm`；导出 `model.glb`；写 `report.json` 并自校验（对象 id 集合、几何类型、几何 CRC、隐藏对象、分区计数、图层数与视图数）。
- 材质在 Rhino 里只设基础 PBR（漫反射/金属度/粗糙度/自发光），真正的渲染材质在 Blender 的 `look.json` 里重建。

### 3. 主视角与预览（`rhino_view.py`）
- `previews[]` 逐条切显示模式 / 相机 / 目标 / 焦距，用 `ViewCapture` 截图到 `work_dir/<name>.png`，驱动拿到后再复制到 `out`（中文路径安全）。
- `hero` 设置主视角（默认着色模式，关网格与坐标轴）并把当前图层切到 `current_layer_key`，保存 `views_out.3dm`，重新校验并回读文件内视图确认相机真的写进了文件。

### 4. Blender 场景（`blender_build.py`）
- 清空当前场景 → 导入 `model.glb` → 按 `product` 缩放/居中/落地（`fit_height` 优先）→ 应用 `nudges` 微调个别对象（只做渲染对齐，不改源几何）。
- 通过导入材质名 `M-<key> …` 前缀找到材质，用 `materials.<key>` 的配方整体重建为 Principled BSDF 节点树；支持 `bump`（噪波凹凸+粗糙度扰动）与 `glow`（按世界 Z 的暖色内透光渐变）。
- `studio` 搭暖色桌面场景：木纹桌面、墙面 + 自发光窗、纱帘、陶瓷杯/书/绿植等虚化道具、出雾口雾气条带（`PROP_Mist*`）与隐藏的暖色渐变备用背景 `SCN_ShotBackdrop`。可逐项开关，`enabled:false` 只留产品。
- `lights` 固定窗光主光 + 左轮廓光 + 正面补光 + 顶柔光 + 背轮廓光，外加一圈内部暖色点光（从花瓣缝隙透出）与一颗 LED 小点光。
- `camera` 用球坐标 `az/el/dist/lens` 对准 `target`，对焦到 `FOCUS_Target`，`fstop` 控制景深；`render` 设 Cycles（GPU OPTIX，失败自动回退 CPU）、采样/自适应阈值/降噪、AgX + Punchy、曝光。
- 保存 `scene.blend`，输出路径写相对路径 `//`（如 `//render_hero.png`）；写 `blender_build_report.json`。

### 5. 多角度出图（`blender_shots.py`）
- 读 `shots.json`，每张可 `use_hero:true` 复用主相机，或用 `az/el/dist/lens/target/fstop` 新机位。
- `hide_env` 可隐藏 `wall_window`、`curtains`、`props`、`mist` 或某个对象名；`backdrop:true`（可带 `radius/zcenter/target`）把暖色渐变背景板摆到镜头背后，适合背对窗户的侧后视角。
- `--preview` 渲染到 `preview_dir`（默认 512px / 24 spp），`--final` 渲染到 `output_dir`（默认 1536px / 192 spp，可 `archive_dir` 另存一份）。`--only <子串>` 只跑某一张。
- 每张结束都会还原相机、隐藏状态与渲染参数，**不改磁盘上的 `.blend`**；写 `shots_report.json`（每张耗时、字节数、机位）。

### 6. 图例与文档
- `make_legend_data.py` 把 `zones.json`（加 `note` / `legend_name` / `legend_group`）和 `report.json` 的对象数转成图例 JSON。
- `make_legend.ps1` 输出 1760px 宽的色块图例 PNG（A4 横向比例），自动用 ASCII 临时文件再移动，支持中文输出路径。
- 中文交付说明（分区表、Blender 场景与渲染设置、校验结果）由工作者参照图例和 `report.json` 撰写，数字必须来自报告，不编造。

## 脚本一览

| 脚本 | 运行环境 | 作用 |
| --- | --- | --- |
| `scripts/rbr_rhino_common.py` | Rhino 内部（IronPython / Python 3） | 公共函数：配置读写、日志与 `*_done.txt` 标记、颜色转换、CRC、`verify_3dm`、写 3dm、导出 GLB |
| `scripts/rhino_inventory.py` | Rhino 内部 | 盘点对象/图层/材质，输出 `inventory.json` + 摘要 |
| `scripts/rhino_zone.py` | Rhino 内部 | 分区配色主脚本（匹配→建层→建材质→赋属性→隐藏参考层→删旧层→写 3dm→导出 GLB→校验） |
| `scripts/rhino_view.py` | Rhino 内部 | 预览截图 + 保存主视角 + 校验 + 视图回读 |
| `scripts/run_rhino_job.py` | 外部 Python 3 | 无头启动 Rhino 并等待 `*_done.txt`，打印日志；可把中文路径转 8.3 短路径 |
| `scripts/blender_build.py` | Blender 5.x | 从 `look.json` 重建场景、材质、灯光、相机、渲染设置并保存 `.blend` |
| `scripts/blender_shots.py` | Blender 5.x | 按 `shots.json` 批量预览/终渲多角度图并还原现场 |
| `scripts/blender_mcp.py` | 外部 Python 3 | BlenderMCP socket 客户端：`ping` / `info` / `code` / `run`，用于交互式调参与在活会话里跑上面两个脚本 |
| `scripts/make_legend_data.py` | 外部 Python 3 | `zones.json` + `report.json` → 图例 JSON |
| `scripts/make_legend.ps1` | PowerShell + GDI+ | 图例 JSON → 彩色图例 PNG |

## 不可协商的规则

1. **永不覆盖原始 `.3dm`**。所有 Rhino 作业都在工作目录的副本上跑；`source_3dm` 指向副本，产出写到 `*_out.3dm`。
2. **几何零改动**。只允许改对象属性（图层、颜色来源、材质来源），完成后必须通过 `verify_3dm`：对象 id 集合一致、几何类型差异 0、几何 CRC 差异 0、原始隐藏对象仍隐藏。
3. **配置先行**。分区规则、材质、机位都写进 JSON；脚本里不硬编码具体模型的路径、对象 id、色值。
4. **先预览后终渲**。批量出图一律先 `--preview` 看 512px 小图和 `shots_report.json`，确认后再 `--final`；不要在没看预览的情况下直接烧 192 spp 终图。
5. **角度必须真的不同**。任意两张图至少相差方位角 40° 或俯仰角 30°，且各自展示不同特征（主视角、低位正面按键/LED、高位俯视顶盘、侧后接口/雾气等）；仅换焦距或挪动几度不算新角度。
6. **交付物有据可查**。图例、说明里的对象数、材质数、图层数、尺寸、字节数全部来自 `report.json` / `views_report.json` / `blender_build_report.json` / `shots_report.json`，不手写猜测数字。
7. **中文路径走 ASCII 中转**。Rhino 读脚本、Blender 读配置、GDI+ 存图都只用 ASCII 路径；中文文件名由驱动或移动/复制步骤落地。

## 参考文档

- `references/workflow.md` — 完整执行手册：每阶段输入输出、检查点、失败重试、交付清单。
- `references/config-schema.md` — 4 份 JSON 配置 + 图例 JSON 的全部字段与默认值。
- `references/material-cookbook.md` — 材质配方速查：塑料/磨砂半透/金属/漆面/自发光/木纹/雾气/背景板的参数范围与调参思路。
- `references/gotchas.md` — 踩过的坑：COM 失效、中文路径、MCP 中文乱码、Principled 输入名、GDI+ 高度公式、备份文件、Blender 内存状态与磁盘 `.blend` 的区别等。
- `templates/` — `zones.example.json`、`views.example.json`、`look.example.json`、`shots.example.json`。
