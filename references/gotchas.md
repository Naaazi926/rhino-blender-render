# 踩坑记录（gotchas）

按阶段整理，都是在这条流水线里真实踩过并已修复的问题。

## Rhino 自动化

1. **COM 自动化不可靠**：`GetActiveObject` / `Marshal.GetActiveObject` 在多个 Rhino 实例或 GUI 已打开时会失败（拿不到对象或连到错误实例）。不要用 COM 驱动 Rhino。
2. **不要用键盘注入（SendKeys）**：焦点、输入法、弹窗都会让脚本漂移。统一用无头启动：
   ```
   Rhino.exe /nosplash /notemplate /runscript="_-Open <ascii copy.3dm> _-RunPythonScript <script.py>"
   ```
   脚本从环境变量 `RBR_CFG` 读配置，结束写 `<work>/<stem>_log.txt` 与 `<stem>_done.txt`（`OK` 或 `ERR: ...`）。`run_rhino_job.py` 轮询 marker，超时或结束后 `taskkill /PID <pid> /T /F` 清理进程。
3. **`/runscript` 命令里的路径不能有空格/中文**：`_Open` 和 `_-RunPythonScript` 遇到空格会断行。`run_rhino_job.py` 用 `GetShortPathNameW` 转 8.3 短路径；中文路径不可靠，所以 Rhino 读写的文件一律放 ASCII `work_dir`。
4. **别把 `source_3dm` 指向原件**：Rhino 打开、保存、写 `.3dmbak`/`.rhl` 都可能动到原文件目录。先复制到工作目录。
5. **`Write3dmFile` 用 `FileWriteOptions`**：设置 `SuppressDialogBoxes=True`、`UpdateDocumentPath=False`，否则可能弹覆盖/路径对话框或改变文档路径。写前先删旧文件，写完检查 `os.path.exists` 和字节数。
6. **`IsHidden` 不一定存在**：直接用 `o.IsHidden` 在部分对象上抛异常；`Attributes.Mode == Hidden` 才是稳定判据（`obj_hidden_live` 两者都查，但以 `Attributes.Mode` 为准）。隐藏对象在 `doc.Objects` 里依然存在，`Objects.Count` 包含它们。
7. **必须“先匹配、后修改”**：先对所有可见对象跑完分区匹配、冲突检测、数量校验；任何一步失败直接抛异常，文档没被改过，磁盘上不会留下半成品。
8. **改属性用 `ModifyAttributes(id, attrs, True)`**：取 `o.Attributes.Duplicate()` 后改 `LayerIndex`、`ColorSource`、`PlotColorSource`、`ObjectColor`、`PlotColor`、`MaterialSource`、`RenderMaterial`，再用 `doc.Objects.ModifyAttributes(o.Id, a, True)`。直接改 `o.Attributes` 不会生效。
9. **对象级材质 vs 图层级材质**：可见对象用 `MaterialFromObject` + 分区 `RenderMaterial`；隐藏对象用 `MaterialFromLayer` 并留在隐藏参考层。图层自身的 `RenderMaterialIndex` 要设回 `-1`，否则图层材质会盖过/干扰统计。
10. **`RenderMaterial` 创建与计数**：`RenderMaterial.CreateBasicMaterial(mat, doc)` 后 `doc.RenderMaterials.Add(rm)`，加完检查 `Count` 是否 +1（有时返回对象但没加入）。同名材质先查重再复用。
11. **`material.ToPhysicallyBased()` 后设 `PhysicallyBased` 属性**（`BaseColor` 为 `Color4f` 0–1，`Emission` 也是 `Color4f`），个别版本可能抛异常——`rhino_zone.py` 里包了 try，失败时至少保留 `DiffuseColor`。
12. **删旧图层要自深向浅、多轮重试**：空图层不一定一次删得掉；按 `FullPath` 层级深度倒序，循环最多 16 轮，直到没有旧图层。若旧图层上仍有对象（`strict:false` 的未匹配对象），删不掉并会在日志里列出。
13. **删除旧图层前先切当前图层**：旧图层若还是当前图层可能删不掉；建好新层后立刻 `SetCurrentLayerIndex` 到 `current_layer`。
14. **颜色来源**：把对象设成 `ObjectColorSource.ColorFromLayer` / `ObjectPlotColorSource.PlotColorFromLayer`，显示色就跟着图层色走；父图层被锁定/隐藏时子层的可见性以子层为准。
15. **隐藏参考层最后建**：Rhino 图层树按创建顺序追加，最后建隐藏参考层（`99`）才会排在最下面。创建后 `IsVisible=False, IsLocked=True, IsExpanded=False`。
16. **`File3dm` 读回校验**：`Rhino.FileIO.File3dm.Read(path)` 可以脱离文档读文件，用来核对对象 id、几何类型、`DataCRC(0)`、`Attributes.Mode`、`MaterialSource`、图层、`RenderMaterials`、`Views`。`doc.Views` 的视图只有保存后才能从文件里读回（`f.Views` 每项 `.Viewport.CameraLocation/Camera35mmLensLength`）。
17. **GLB 导出**：`Rhino.FileIO.FileGltf.Write(path, doc, opts)`，`FileGltfWriteOptions` 的关键项：`MapZToY=True`（转成 glTF 的 Y-up）、`ExportMaterials=True`、`UseDisplayColorForUnsetMaterials=True`、`UseRenderMeshes=True`、`ExportVertexNormals=True`、`ExportLayers=True`、`UseDracoCompression=False`。导出前删旧文件，写完检查存在与大小。导出的 `useRenderMeshes` 会用 Render 网格（可能比视口网格粗/细，以实际预览为准）。
18. **IronPython 2.7 语法**：Rhino 9 的 `_-RunPythonScript` 可能跑在 IronPython 2.7 兼容层，脚本里不要用 f-string、`pathlib`、`nonlocal`；中文字符串用 `u'...'` 或 `# -*- coding: utf-8 -*-`；`os.makedirs` 前先 `os.path.isdir` 判存在。
19. **视口截图**：先 `rs.ViewDisplayMode` + `rs.ViewCameraTarget` + `rs.ViewCameraLens`，再 `doc.Views.Redraw(); Rhino.RhinoApp.Wait()`，等 `settle` 秒后 `ViewCapture.CaptureToBitmap(doc.Views.ActiveView)`；`ScaleScreenItems=False, DrawGrid=False, DrawAxes=False, DrawGridAxes=False, TransparentBackground=False`。截图后 `bmp.Save(path, ImageFormat.Png)` 再 `Dispose()`。`DisplayModeDescription.FindByName(mode)` 找不到时返回 None，`vp.DisplayMode` 赋值前先确认。
20. **截图/保存路径**：`Bitmap.Save` 和 3dm 写入在中文路径下都可能失败 —— 先写 ASCII 工作目录再 `shutil.copyfile` 到中文交付路径（`rhino_view.py` 已这么做）。

## Windows / Python / PowerShell

21. **PowerShell 中文乱码**：管道/重定向时先 `[Console]::OutputEncoding=[Text.Encoding]::UTF8`；读文件用 `-Encoding UTF8`。外部 Python 脚本开头 `sys.stdout.reconfigure(encoding='utf-8')`。
22. **MCP stdout 中文乱码**：BlenderMCP 回传或控制台打印的中文经常变成 `?`/乱码，**不要依赖 stdout 里的中文**。让脚本把结果写进 UTF-8 JSON/TXT 文件（`report.json`、`*_log.txt`）再读；`blender_shots.py` 的进度行用 `encode('ascii','replace')` 打印只是防止控制台崩。
23. **GDI+ 存图到中文路径失败**：`$bmp.Save('D:\...\中文.png')` 常报“GDI+ 中发生一般性错误”。`make_legend.ps1` 先存到 `%TEMP%\rbr_legend\legend_xxxxxxxx.png`（纯 ASCII）再 `Move-Item` 到目标路径。
24. **图例高度公式**：`H = 132 + 节数×(46+40) + 行数×44 + 124 (+22×subtitle_lines)`；高度不够时最后的 footer 或最后一行会被裁掉，像素少了没有报错，只能目视发现。改字体/行高后记得同步改公式。副标题两行会压到分隔线时设 `subtitle_lines: 2` 或缩短副标题。
25. **长中文路径与空格**：`os.path.join` 后传给 Rhino 命令行的路径要短、无空格；子进程参数用列表传（`subprocess.Popen(cmdline)` 里自己拼引号时注意 `/runscript="..."` 整段带引号）。

## Blender

26. **Principled BSDF 输入名（Blender 4.x/5.x）**：`Base Color`、`Metallic`、`Roughness`、`IOR`、`Alpha`、`Specular IOR Level`（不是 `Specular`）、`Transmission Weight`（不是 `Transmission`）、`Coat Weight` / `Coat Roughness`（不是 `Clearcoat`）、`Sheen Weight`、`Anisotropic`、`Subsurface Weight` / `Subsurface Radius` / `Subsurface Scale` / `Subsurface Anisotropy`、`Emission Color` / `Emission Strength`。写不存在的输入会报 `KeyError`，`set_in()` 先判断 `name in bsdf.inputs` 并打印 `missing input`。
27. **材质名匹配**：Rhino 里的渲染材质名形如 `M-R01 花瓣外壳｜磨砂半透`。GLB 导入 Blender 后名字可能带 `.001` 后缀或空格被替换；`blender_build.py` 用 `m.name.split(' ')[0]` 取前缀当 key，所以 Rhino 材质名必须保持 `M-<key>` 后跟一个空格再接说明；`look.json` 的配方键写 `R01` 或 `M-R01` 都行。
28. **wipe_scene 后材质/世界残留**：`wipe_scene()` 删对象、集合、网格、曲线、材质、灯光、相机、图片；世界 `RBR_World` 单独复用。在活着的 GUI 里重复 build 时，旧的孤立数据块不会影响渲染，但会让 `bpy.data.materials` 计数略高——报告里的 `product_materials` 只统计 `M-` 前缀。
29. **Nudges 矩阵左乘**：`o.matrix_world = Matrix.Translation(tr) @ o.matrix_world` 是世界坐标平移；必须在 `view_layer.update()` 之后做，否则 `matrix_world` 还是旧值。过滤条件里 `min_world_z`/`max_world_z` 判定用的是对象包围盒的世界 Z 范围（`min(zs) <= min_world_z` 跳过，`max(zs) >= max_world_z` 跳过）。
30. **相机公式**：`az` 从 +X 轴向 −Y 方向量：`loc=(d·cos(el)·cos(az), −d·cos(el)·sin(az), tz+d·sin(el))`，`rotation = (target−loc).to_track_quat('-Z','Y')`。`az=0` 在 +X 侧，`az=90` 在 −Y 侧（正面），`az=180` 在 −X 侧（侧后），角度增大是从上方看顺时针。
31. **GPU 设置**：`bpy.context.preferences.addons['cycles'].preferences.compute_device_type='OPTIX'; get_devices(); d.use = d.type in (compute,'CUDA',...)`，没有设备时回退 CPU；后台无头模式（`-b`）也可用，但必须在 `--factory-startup` 或用户偏好里已启用插件才稳。`sc.cycles.denoiser='OPTIX'` 在无 OptiX 的机器上可能失败（已 try）。
32. **活会话 ≠ 磁盘 `.blend`**：在开着的 Blender 里用 MCP 建/改的场景（比如临时新建的 `SCN_ShotBackdrop`、隐藏状态、测试相机）不会自动写回磁盘。`blender_shots.py` 每次渲染前重置状态、`finally` 里恢复相机/隐藏/分辨率/采样/输出路径，保证不污染现场；但**只有在 `blender_build.py` 里建的 `SCN_ShotBackdrop` 才会被存进 `.blend`**。从旧 `.blend` 起会话时如果缺 `SCN_ShotBackdrop`，`place_backdrop` 返回 False，`backdrop:true` 不生效——重新跑一遍 `blender_build.py` 即可。
33. **渲染输出路径**：`blender_build.py` 把 `look.json` 的 `output_png` 设成 `//...`（相对 `.blend` 目录）或绝对路径；`blender_shots.py` 渲染时临时改成目标文件，结束后恢复。不要直接依赖 `.blend` 里的 `render.filepath` 找多角度图，以 `shots_report.json` 的 `path` 为准。
34. **`blender -b` 与 `--factory-startup`**：`-b --factory-startup -P blender_build.py -- look.json` 最干净；`blender -b scene.blend -P blender_shots.py -- shots.json --final` 打开现成场景。若用 MCP 活会话，`blender_mcp.py run script.py args...` 会以 `sys.argv=[script,'--']+args`、`run_name='__main__'` 执行，和命令行参数约定一致。
35. **多角度“看起来不一样”**：只改焦距、距离或方位角 10–20° 肉眼几乎分不出来（第一版四角度就被打回）。规则：任意两张至少方位角差 ≥40° 或仰角差 ≥30°，且各自展示不同部位；高位俯视要 `hide_env` 墙/窗/帘避免背景穿帮；背对窗户的侧后视角用 `backdrop` 暖色背景板 + 隐藏原场景。
36. **Blender 备份文件**：保存 `.blend` 会生成 `.blend1`（再存多次有 `.blend2` 等），Rhino 写文件生成 `.3dmbak`、`.rhl`。交付前清理这些备份，别让它们混进交付目录。
37. **`shots_report.json` 里的 `ok`**：只要有一张失败就整体 `ok:false` 并以退出码 1 结束；`--only <子串>` 只渲染文件名包含该子串的镜头，可用于补渲单张。
38. **MCP socket 协议**：一次连接一条 JSON（`{'type': 'execute_code', 'params': {'code': ...}}`），回复可能分多个 TCP 包到达，要循环 `recv` 拼到能 `json.loads` 为止；超时用 `s.settimeout`，脚本里做长任务（重建场景/渲染）要给足 timeout（≥300s），短连接 timeout 10s 只用于连接，不用于执行。
39. **修改外观后的重建顺序**：改 `look.json` 的 `studio/lights/materials` 后重新 `blender_build.py` 会整场景重建（清空 + 重新导入 GLB），所以 `nudges`、`materials` 必须都写在同一份 `look.json` 里，别只在活会话里手改；手改的参数要回写配置才算数。
40. **`bpy.ops.import_scene.gltf` 前的集合**：`import_product` 先记录导入前对象集合，再对新增顶层对象建 `PRODUCT_ROOT` 空物体并父级化（保持世界矩阵），缩放/旋转/平移都在 root 上做；产品内部对象名保持导入名（`PROP_`/`SCN_` 前缀用于区分场景对象与产品对象，产品对象不要用这些前缀命名）。
