# Na渲染

> 技能 ID：`rhino-blender-render`

Rhino 分区配色 → Blender Cycles 产品渲染流水线，打包成一个可复用的 [OpenCode](https://opencode.ai) 技能（skill）。

**一句话**：把 Rhino 模型复制一份 → 用 `zones.json` 给可见对象按渲染分区整理图层、配色、生成分区渲染材质并导出 GLB（原始隐藏对象保留到隐藏参考层）→ 用 `look.json` 在 Blender 里按分区重建 PBR 材质、搭暖光桌面场景、布光设相机 → 用 `shots.json` 先低采样预览再多角度终渲 → 自动生成分区配色图例 PNG，最后交付 `.3dm` + `.blend` + 终图 + 图例。

全程 **配置驱动**、**源文件只读**、**几何零改动**（只改对象属性，写完用对象 id / 几何类型 / CRC 逐项校验）。

> 本仓库只包含通用脚本、配置模板与文档，**不包含任何具体产品的 CAD 模型、渲染图或 `.blend` 文件**。

## 它是怎么工作的

```
source_copy.3dm（原始文件的副本）
   │  rhino_inventory.py   盘点对象/图层/包围盒
   ▼
zones.json ── rhino_zone.py ──► zones_out.3dm + model.glb + report.json（自校验）
views.json ── rhino_view.py ──► 预览 PNG + views_out.3dm（主视角）
look.json  ── blender_build.py ──► scene.blend（材质/场景/灯光/相机/Cycles）
shots.json ── blender_shots.py ──► preview/*.png（512px 预览）→ 终图 *.png（1536px）
zones.json + report.json ── make_legend_data.py + make_legend.ps1 ──► 分区配色图例.png
```

三份核心配置各有分工：**`zones.json` 管「什么对象属于哪个分区、显示什么色」**，**`look.json` 管「每个分区在渲染里长什么样、场景怎么搭」**，**`shots.json` 管「从哪些角度出哪些图」**。

## 目录结构

```
rhino-blender-render/
├── SKILL.md                      # 技能入口「Na渲染」（OpenCode 读取的 frontmatter + 工作流）
├── README.md
├── LICENSE
├── .gitignore
├── references/
│   ├── workflow.md               # 分阶段执行手册 + 交付清单 + 检查清单
│   ├── config-schema.md          # 所有 JSON 配置字段与默认值
│   ├── material-cookbook.md      # 材质配方速查（塑料/半透/金属/自发光/木纹/雾气…）
│   └── gotchas.md                # 踩过的坑（Rhino 自动化、中文路径、Blender 5 输入名…）
├── templates/
│   ├── zones.example.json        # 分区 + 材质 + 匹配规则示例
│   ├── views.example.json        # 预览与主视角示例
│   ├── look.example.json         # 场景 / 材质 / 灯光 / 相机 / 渲染示例
│   └── shots.example.json        # 多角度出图示例
└── scripts/
    ├── rbr_rhino_common.py       # Rhino 侧公共库（校验、写 3dm、导出 GLB、日志）
    ├── rhino_inventory.py        # 阶段 0：盘点
    ├── rhino_zone.py             # 阶段 1：分区配色 + GLB + 校验
    ├── rhino_view.py             # 阶段 1b：预览截图 + 保存主视角 + 校验
    ├── run_rhino_job.py          # 外部驱动：无头启动 Rhino 并等待结果
    ├── blender_build.py          # 阶段 2：搭建 Blender 场景并保存 .blend
    ├── blender_shots.py          # 阶段 3：批量多角度预览/终渲
    ├── blender_mcp.py            # BlenderMCP socket 客户端（交互式调参用）
    ├── make_legend_data.py       # 阶段 4a：zones.json + report.json → 图例 JSON
    └── make_legend.ps1           # 阶段 4b：图例 JSON → 彩色图例 PNG
```

## 作为 OpenCode 技能安装

OpenCode 会从全局 `~/.config/opencode/skills/<skill-id>/SKILL.md` 或项目 `.opencode/skills/<skill-id>/SKILL.md` 发现技能。把本仓库克隆到全局技能目录即可随用随调：

```powershell
# Windows 下 ~/.config 即 %USERPROFILE%\.config
git clone https://github.com/<你的用户名>/rhino-blender-render.git "$env:USERPROFILE\.config\opencode\skills\rhino-blender-render"
```

或克隆到任意位置后把整个目录复制/链接到 `skills/rhino-blender-render`。之后在 OpenCode 里提到「Rhino 分区配色」「Blender 产品渲染」「多角度出图」「配色图例」等，技能就会被加载；也可以直接把 `SKILL.md` 当作手册手动照着做。

不通过 OpenCode 也能用：按 `SKILL.md` / `references/workflow.md` 的命令顺序手动执行脚本。

## 环境要求

- Windows + **Rhino 9**（脚本用到 `FileGltf.Write`、`RenderMaterial`、`ViewCapture`）
- **Blender 5.x**（在 5.3 验证；Cycles + OptiX，无 GPU 自动回退 CPU）
- Python 3（系统 Python 或 Blender 自带 `python.exe`，只用来驱动脚本）
- PowerShell 5+（`make_legend.ps1` 依赖 `System.Drawing`）
- 可选：[BlenderMCP](https://github.com/ahujasid/blender-mcp) 插件（Blender 内监听 `127.0.0.1:9876`），用于交互式调材质/灯光；批处理不依赖它

## 快速开始

```powershell
# 0) 准备纯 ASCII 工作目录并复制原始模型（永远不要改原件）
mkdir C:\rbr_work\demo
copy "你的模型.3dm" C:\rbr_work\demo\source_copy.3dm

# 1) 盘点对象（只读）
python scripts\run_rhino_job.py --script scripts\rhino_inventory.py --config C:\rbr_work\demo\inv.json --open C:\rbr_work\demo\source_copy.3dm

# 2) 按 inventory_summary.txt 写 zones.json（参考 templates\zones.example.json），然后分区配色 + 导出 GLB
python scripts\run_rhino_job.py --script scripts\rhino_zone.py --config C:\rbr_work\demo\zones.json --open C:\rbr_work\demo\source_copy.3dm

# 3) 可选：预览截图 + 保存主视角（配置 views.json）
python scripts\run_rhino_job.py --script scripts\rhino_view.py --config C:\rbr_work\demo\views.json --open C:\rbr_work\demo\zones_out.3dm

# 4) 搭建 Blender 场景（配置 look.json）
& "D:\Blender\5.3\blender.exe" -b --factory-startup -P scripts\blender_build.py -- C:\rbr_work\demo\look.json

# 5) 多角度出图（配置 shots.json）：先预览，确认后再终渲
& "D:\Blender\5.3\blender.exe" -b C:\rbr_work\demo\scene.blend -P scripts\blender_shots.py -- C:\rbr_work\demo\shots.json --preview
& "D:\Blender\5.3\blender.exe" -b C:\rbr_work\demo\scene.blend -P scripts\blender_shots.py -- C:\rbr_work\demo\shots.json --final

# 6) 图例
python scripts\make_legend_data.py --zones C:\rbr_work\demo\zones.json --report C:\rbr_work\demo\report.json --out C:\rbr_work\demo\legend_data.json --title "分区配色图例"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\make_legend.ps1 -DataPath C:\rbr_work\demo\legend_data.json -OutPath "C:\交付\分区配色图例.png"
```

`run_rhino_job.py` 默认的 Rhino 路径是 `D:/Rhino 9/System/Rhino.exe`，不同机器请用 `--rhino` 或环境变量 `RHINO_EXE` 指定；Blender 同理替换路径。`inv.json` 只需 `{"work_dir": "C:/rbr_work/demo"}`。

## 关键约定

- **工作目录纯 ASCII**（`C:/rbr_work/<project>`）；中文路径只出现在交付用的 `out` / `final_3dm` 字段，由脚本内部复制落地。
- **几何零改动**：`rhino_zone.py` 只改对象属性（图层/颜色来源/材质），产出 `zones_out.3dm` 必须通过 `verify_3dm`（对象 id 集合一致、几何类型与 CRC 差异 0、原始隐藏对象仍隐藏并全部位于隐藏参考层）。
- **材质名约定**：Rhino 渲染材质名 `M-<key> <说明>`；`look.json` 的 `materials.<key>` 按 `M-<key>` 前缀匹配并整体重建为 Principled BSDF 节点树。
- **先预览后终渲**：`blender_shots.py --preview` 出 512px / 24 spp 小图，确认后 `--final` 出 1536px / 192 spp 终图；脚本结束会还原相机、隐藏状态与渲染参数，不改磁盘 `.blend`。
- **角度规则**：任意两张图至少方位角差 ≥ 40° 或仰角差 ≥ 30°，且展示不同部位（主视角、低位正面按键/LED、高位俯视顶盘、侧后接口/雾气）。

## 已验证范围

- Rhino 9：172 对象模型的分区配色与隐藏层迁移，校验全过；GLB 导出、视口预览、主视角保存并回读。
- Blender 5.3：Cycles OptiX，1536×1536 / 192 spp / 自适应 0.012 / OptiX 降噪，AgX + Punchy + 曝光 −0.12；暖光桌面场景（木纹、窗光、纱帘、道具、雾气、内部点光）与 4 个差异明显的机位。
- 图例：PowerShell GDI+ 输出 1760px 宽中文图例（含 ASCII 临时文件中转）。

## 已知限制

- 脚本按 Rhino 9（Windows）与 Blender 5.x 的 API 编写；更低版本可能需要调整 `RenderMaterial`、`FileGltfWriteOptions`、Principled BSDF 输入名或色彩管理枚举。
- `blender_build.py` 的场景（桌面、墙窗、纱帘、道具、雾气、灯光）是围绕「小型桌面产品」设计的模板；大尺寸模型请按 `references/config-schema.md` 调整坐标、比例与灯光功率。
- 没有 GPU/OptiX 时自动回退 CPU，192 spp 终图会慢很多，建议先用 `--preview` 或降低 `final.samples`。

## 许可

[MIT](LICENSE)
