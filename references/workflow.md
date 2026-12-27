# 执行手册（workflow）

本手册按阶段列出每一步的输入、操作、产物和检查点。所有命令里的路径都是示例，按项目替换。

约定：
- `<work>` = 纯 ASCII 工作目录，如 `C:/rbr_work/demo`（放副本、中间 `.3dm`、GLB、`.blend`、日志、JSON）。
- `<deliver>` = 交付目录（可含中文），放最终 `.3dm`、`.blend`、终图、预览、图例、说明。
- `PY` = 任意 Python 3（可用 Blender 自带 `python.exe`）；`RHINO_EXE`、`BLENDER_EXE` 为可执行文件路径。

---

## 阶段 0：准备与盘点

1. 建工作目录，复制原始 `.3dm`：
   ```
   mkdir C:\rbr_work\demo
   copy "<原始>.3dm" C:\rbr_work\demo\source_copy.3dm
   ```
   **永远不要**把 `source_3dm` 指向原始文件，也永远不要用 Rhino 打开原件后保存。
2. 写 `inv.json`：`{"work_dir": "C:/rbr_work/demo"}`。
3. 运行盘点：
   ```
   python scripts/run_rhino_job.py --rhino "<RHINO_EXE>" --script scripts/rhino_inventory.py --config C:/rbr_work/demo/inv.json --open C:/rbr_work/demo/source_copy.3dm
   ```
4. 阅读 `inventory_summary.txt`。记录：
   - 对象总数、可见/隐藏数、图层数、现有渲染材质、视图名；
   - 每个原图层里的对象名与包围盒 → 决定分区（按部件功能分组，而不是按原图层照搬）；
   - 哪些对象是隐藏参考（隐藏对象不参与配色，最终统一进隐藏参考层）。

检查点：`rhino_inventory_done.txt` 内容为 `OK`。

---

## 阶段 1：分区配色 + GLB（`rhino_zone.py`）

1. 写 `zones.json`（参考 `templates/zones.example.json`）：
   - `layers[]` 顺序即图层树顺序：父图层（`parent: null`、无 `match`）+ 分区图层（`parent` 指向父层，带 `match` 与 `material`）。
   - 每个分区先写最具体的规则（`ids` 或 `name_contains`），再用 `expect` 锁定数量；第一次跑可以省略 `expect`，看日志里的 `matched N objects` 后补上。
   - `material.name` 默认 `M-<key> <名称>`；Blender 端只按 `M-<key>` 前缀匹配，所以 `key` 要稳定（如 `R01`、`S01`）。
2. 运行：
   ```
   python scripts/run_rhino_job.py --rhino "<RHINO_EXE>" --script scripts/rhino_zone.py --config C:/rbr_work/demo/zones.json --open C:/rbr_work/demo/source_copy.3dm
   ```
3. 读日志尾部（`<work>/rhino_zone_log.txt`）：
   - `snapshot: N objects (V visible, H hidden), M original layers`
   - 每个分区的 `matched n objects`
   - `assigned V visible objects (object-level materials: V), moved H hidden objects to [99 ...]`
   - `deleted K old layers; remaining old layers: none`
   - `GLB export -> ... ok=True`
   - `verify ok=True | src objs=.. out objs=.. | ids_equal=True only_src=0 only_out=0`
   - `geometry type diffs=0 ; geometry CRC diffs=0`
   - `src hidden=H -> still hidden=H on ref layer=H`
   - `material source={'MaterialFromObject': V, 'MaterialFromLayer': H}`
4. 失败处理（脚本在改文档前就中止，不会写出半成品）：
   - `matched no zone`：看日志列出的 `短id/名称/L图层`，补规则或把该对象归入正确的分区。
   - `matched both A and B`：两个分区规则重叠，收紧其中一个（更精确的 `name_contains` 或改用 `ids`）。
   - `matched n objects but expect=m`：数量变化说明规则抓多了/抓少了，核对后修改规则或 `expect`。
   - `could not delete old layers`：旧图层上仍有未匹配对象（通常 `strict:false` 导致），去掉 `strict:false` 或补规则。
5. 复制交付：
   - `<work>/zones_out.3dm` → 经 `rhino_view.py` 写成最终 `.3dm`（推荐，顺便保存主视角/预览）；
   - 若不做主视角，直接把 `zones_out.3dm` 复制到交付目录（中文文件名由资源管理器/`copy` 完成）。

检查点：`report.json` 中 `ok: true`，`verify.problems` 为空。

---

## 阶段 1b：主视角与 Rhino 预览（`rhino_view.py`，可选但推荐）

1. 写 `views.json`（参考 `templates/views.example.json`）。相机/目标坐标是该模型在 Rhino 里的世界坐标，先用 `inventory.json` 的包围盒估算，再试拍调整。
2. 运行：
   ```
   python scripts/run_rhino_job.py --rhino "<RHINO_EXE>" --script scripts/rhino_view.py --config C:/rbr_work/demo/views.json --open C:/rbr_work/demo/zones_out.3dm
   ```
3. 产物：`<work>/<preview name>.png`、`<work>/views_out.3dm`、`views_report.json`。
4. 把预览 PNG 复制到交付目录（中文文件名），把 `views_out.3dm` 复制为最终中文名 `.3dm`。
5. 检查点：`views_report.json` 的 `ok: true`；`saved_views_in_file` 含预期相机与焦距；`verify.ok: true`。

注意：`zones_out.3dm`（阶段 1 产物）与 `views_out.3dm`（阶段 1b 产物）几何完全相同，只是后者多了保存的主视角。二选一做最终 `.3dm`，不要交付两份。

---

## 阶段 2：Blender 场景（`blender_build.py`）

1. 写 `look.json`（参考 `templates/look.example.json`）。建议流程：
   - 第一遍用默认/简单配方只跑通导入与构图（确认 `product world bbox` 与预期一致、镜头能框住产品）。
   - 再用 BlenderMCP 交互式调材质：改 `look.json` → `blender_mcp.py run scripts/blender_build.py look.json` 重建，或 `blender_mcp.py code <片段.py>` 直接改当前场景试参数；满意后把参数写回 `look.json` 再重建一次，保证 `.blend` 可复现。
2. 批处理构建：
   ```
   "<BLENDER_EXE>" -b --factory-startup -P scripts/blender_build.py -- C:/rbr_work/demo/look.json
   ```
   交互式构建（需要 Blender 已开 BlenderMCP 插件）：
   ```
   python scripts/blender_mcp.py run scripts/blender_build.py C:/rbr_work/demo/look.json --timeout 300
   ```
3. 产物：`<work>/scene.blend`、`<work>/blender_build_report.json`、`<work>/blender_build_log.txt`。
4. 检查点（日志）：
   - `imported N objects (M meshes, K top-level roots)`
   - `product placement: scale=... offset=...`
   - `imported product materials: ['M-R01', ...]` 与 `material M-R01 <- recipe (...)` 一一对应，没有 `WARNING: no imported material for recipe`
   - `render: CYCLES GPU OPTIX ...`（无 GPU 时回退 CPU，日志会写 `falling back to CPU`）
   - `saved blend: ... exists=True bytes=...`
   - 末尾 `BUILD_OK`。
5. 常见修正：
   - 产品太大/太小/不在画面：改 `product.fit_height/center_xy/bottom_z`，或相机 `dist`。
   - 某个对象遮挡/穿插：用 `nudges`（按材质前缀 + `min_polys`/`min_world_z`/`max_world_z` 过滤）在 Blender 里微量平移，**不改源几何**。
   - 雾气/内部点光位置不对：按 `product world bbox` 调整 `studio.mist.outlet`、`lights.inner`、`lights.led`。

---

## 阶段 3：机位预览 → 终渲（`blender_shots.py`）

1. 写 `shots.json`（参考 `templates/shots.example.json`）。机位设计规则：
   - 每张图与其它图至少相差 **方位角 ≥ 40° 或俯仰角 ≥ 30°**；
   - 每张图有明确的展示重点：主视角（3/4 俯视整体）、低位正面（按键 / LED / 近地材质）、高位俯视（顶盘 / 出雾口）、侧后视角（接口 / 侧格栅 / 雾气）；
   - `az` 是从 +X 轴向 −Y 方向量的方位角，`el` 是仰角，`dist` 是相机到目标的米数。
2. 预览：
   ```
   "<BLENDER_EXE>" -b C:/rbr_work/demo/scene.blend -P scripts/blender_shots.py -- C:/rbr_work/demo/shots.json --preview
   ```
   输出到 `preview_dir`（同名 PNG，512px / 24 spp）。看全部小图，或拼一张 contact sheet 检查角度差异、裁切、穿帮、背景。
3. 调整后再预览，直到满意，然后终渲：
   ```
   "<BLENDER_EXE>" -b C:/rbr_work/demo/scene.blend -P scripts/blender_shots.py -- C:/rbr_work/demo/shots.json --final
   ```
   也可以只跑某一张：`--final --only 03`。
4. 在开着的 Blender（已载入 `scene.blend`，BlenderMCP 在线）里跑：
   ```
   python scripts/blender_mcp.py run scripts/blender_shots.py C:/rbr_work/demo/shots.json --preview
   ```
   脚本结束时会把相机、隐藏状态、渲染参数恢复原样，磁盘上的 `.blend` 不会被改。
5. 检查点：`shots_report.json` 中 `ok: true`，每张图 `ok: true` 且 `bytes > 0`；逐张打开终图确认无噪点、无穿帮、主体清晰。
6. 复制终图到交付目录 / 桌面，清理旧版本角度图，避免新旧混放。

背景说明：
- 主视角与低位正面：保留 `wall_window`（墙 + 发光窗 + 纱帘）和 `props`，有生活场景氛围。
- 高位俯视：`hide_env: ["wall_window","curtains"]` 后桌面木纹铺满画面，画面干净；`props` 可按构图保留或隐藏。
- 背对窗户的侧后视角：`hide_env: ["wall_window","curtains","props","mist"]` + `backdrop: {...}`，暖色渐变背景板自动摆到镜头背后；需要保留雾气时不要把 `mist` 放进 `hide_env`。

---

## 阶段 4：图例与说明文档

1. 给 `zones.json` 每个分区补 `legend_name`（可省）、`note`（材质/作用一句话）、父图层补 `legend_group`（图例分节标题）。
2. 生成图例 JSON：
   ```
   python scripts/make_legend_data.py --zones C:/rbr_work/demo/zones.json --report C:/rbr_work/demo/report.json --out C:/rbr_work/demo/legend_data.json --title "<标题>" --subtitle "<副标题：对应文件/对象统计/场景文件>" --footer "<说明>"
   ```
3. 生成 PNG（输出路径可含中文；脚本内部走 ASCII 临时文件再移动）：
   ```
   powershell -NoProfile -ExecutionPolicy Bypass -File scripts/make_legend.ps1 -DataPath C:/rbr_work/demo/legend_data.json -OutPath "<deliver>/分区配色图例.png"
   ```
   图高自动计算：`H = 132 + 节数*(46+40) + 行数*44 + 124`（如副标题换行再加 22/行）。行首列是 86×30 圆角色块。
4. 打开图例 PNG 检查：文字无截断、无重叠、色块与 HEX 对应、行数完整。
5. 写 `分区配色说明.md`：交付物清单（文件名、字节数、修改时间）、分区色板表（编号/HEX/图层全路径/对象数/Rhino 材质/Blender 表现）、Blender 场景说明（对象/灯光/材质/渲染设置/相机）、校验结果。所有数字取自 `report.json`、`views_report.json`、`blender_build_report.json`、`shots_report.json`。

---

## 交付清单（典型）

```
<deliver>/
  <模型>_渲染分区配色.3dm      # 分区图层 + 分区材质 + 隐藏参考层 (+ 保存的主视角)
  <模型>_Blender场景.blend     # 可复现的场景（材质/灯光/相机/渲染设置）
  渲染效果图_主视角.png        # 主视角终图
  预览_01..NN_*.png            # Rhino 视口预览（可选）
  分区配色图例.png
  分区配色说明.md
  四角度渲染/                  # 多角度终图（如用户需要）
```

收尾清理：删除工作/交付目录里的 `.3dmbak`、`.rhl`、`.blend1`、`.blend2` 等自动备份；不要删除用户的原始文件。

---

## 自动检查清单（每次交付前）

- [ ] 原始 `.3dm` 未被修改（大小/修改时间与开工前一致）。
- [ ] 最终 `.3dm` 通过 `verify_3dm`：id 集合、几何类型、几何 CRC 全一致；隐藏对象数量不变且都在隐藏参考层。
- [ ] 最终 `.3dm` 中被隐藏参考层是「隐藏 + 锁定」，`MaterialFromLayer`；可见对象都是 `MaterialFromObject` 且引用 `M-*` 渲染材质。
- [ ] `.blend` 的物体数/灯光数/材质数、输出路径、相机与 `blender_build_report.json` 一致。
- [ ] 终图逐张目视检查；多角度图之间角度差异肉眼明显。
- [ ] 图例 PNG 逐行核对；说明文档里的数字与报告一致。
- [ ] 无 `.3dmbak/.rhl/.blend1` 等垃圾文件；旧版角度图已清理。
