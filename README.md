# UV PBR Lab for Blender

![UV PBR Lab: repack or rechart UVs, audit overlaps, and rebake PBR in Blender](docs/uv-pbr-lab-hero.png)

<sub>左侧是合成测试网格的实际 UV 排布，右侧为原创道具流程示意。</sub>

面向 AI 生成模型的 Blender UV 与 PBR 插件：保留源文件，提供可修改的 UV 候选、相交诊断、静态 PBR 迁移和 GLB 导出。**0.3 是可运行的预览版，不代表自动产出已验收游戏资产。**

**English:** A non-destructive Blender add-on for preparing production UVs, verifying overlap, and rebaking static metallic-roughness materials. Rigged assets follow a separate, rest-pose material-transfer workflow. Outputs are review candidates, never automatically passed production assets.

[截图操作指南：安装、道具、UV 检查和角色回烘](docs/usage.zh-CN.md)

## 安装
Blender 4.3+，已验证 4.3.2 Linux。Preferences → Add-ons → 右上菜单 → **Install from Disk**，选择发行的 `UV_PBR_Lab_0.3.0_preview.zip`（不是源代码包）。启用 **UV PBR Lab**。在 3D 视图按 N → **UV PBR**。不联网、不下载模型或依赖；工作进程调用同一 Blender/Cycles。可从任务输出目录读 `process.log`、`errors.log`。

## 静态道具
1. 选活动网格，保留它当前绑定材质所用的活动 UV。选择 **Repack** 复用岛形，或先在 Edit Mode 标好缝再选择 **Unwrap marked seams**。**Prepare UV Copy** 生成独立网格和新 UV；原始拓扑与材质保持不变。准备阶段仍用原始 UV 预览材质。
2. 对副本在 Edit Mode 选屏幕、面板等主表面，点 **Protect Faces + Mark Boundary**。插件记录保护区并标外边为缝。若仍有穿过保护区域的原缝，手工清除后回 Object Mode 运行 **Rebuild UV Copy From Source UV**。清除保护不会擅自抹掉原有缝。UV 支持重复编辑，只要保留原始贴图 UV。
3. 对新副本运行 **Audit Active UV**；静态独占图集用 **Unique 0–1 / lightmap**。平铺/trim/有意叠岛用 **Tiled** 作为诊断，刻意跳过叠岛判断，不作为独占烘焙通过证据。报告内的 `largest_5` 是相交三角索引，不是 Blender 面索引。
4. **Bake Prepared Prop** 用已批准的目标 UV 回烘同一静态网格：Base Color、金属度、粗糙度、AO、Normal、Emission、Alpha。透明模式/阈值在面板明确选择。选择输出目录、贴图尺寸和外扩像素。结果是独立 `game.glb`、纹理、迁移坐标和报告，不替换场景中的资产。为节约显存，使用后台 CPU。任务运行时可按 Esc，未完成的文件没有验收意义。
5. 已在文件中的标准静态 GLB 也可在 **Process Static GLB** 下直接重排或重展。可选的体素重建和减面仅用于实验静态实体，不适用于薄层或绑定模型。默认关闭。重叠候选会记录 `review_overlaps`，不会变成“已通过”；超过六万三角时内嵌相交检查跳过，需对最终低模单独验收。

## 角色
使用 **Character**，选已批准的低模及其源 UV。沿后脑、四肢低可见侧、衣物实际裁片等标缝，保护脸、屏幕特写可见的纹样和手。复制后保留原贴图 UV、其他 UV、网格、权重、形态键和 Armature 引用。新 UV 仍需极限姿态、LOD 和缝边材质测试。**Bake Character Rest Material** 从隔离的静态 Basis 副本烘焙。产物 `material_carrier.glb` 只是材质载体，不是带绑定的角色交付。选择对应的准备副本，执行 **Apply Last Rest Bake to Character Copy**，在另一个保留绑定的 Blender 副本应用贴图，不覆盖原文件。插件检查网格索引、位置、原/目标 UV 签名；修改匹配对象后应重烘。已批准回烘只接受有限面数和无意外重叠的独占 UV（当前 6 万三角上限）。带蒙皮角色需要通过 Blender 正常做骨骼、动画和表情导出与验证，工具不自动重拓扑或交付角色 GLB。只支持单标准材质、无 Armature 以外修改器的这一条路线。

## 兼容范围
- 贴图烘焙：静态单网格、单标准 Principled metallic/roughness 材质，以原始 UV 采样。GLB 不接受扩展、多 primitive/material、动画、额外 UV、形态键或顶点色。对 Blender 副本，材质图限简单静态 UV 图像节点；禁止复杂自定义 shader、程序纹理、高级 PBR 扩展和外部缺图。不把自定义切线、特殊 Alpha 混合、HDR 发光、UDIM 当作已支持。
- 加入原始 PBR 时在 GLB 里使用 ORM（R=AO、G=Roughness、B=Metallic）。源无 AO 时用中性的 AO，不是另加烘焙阴影。法线同新 UV 回烘并输出切线。UV 检测不能证明实际压缩、mip、运行时变形或皮肤细节正确。
- 道具/角色全自动语义分件、薄层/多材质组回烘、完整角色表情/蒙皮画质验证及 Unity 运行时仍在范围外。可能需要美术手工确认切缝、部件投影和阴影。
- 源码仓库只含插件、文档、自产测试样件代码；不含用户原始模型、贴图或现场文件。

## Build and test
`python build_zip.py` generates the installable legacy add-on ZIP (standard Python, no dependencies). From the repo root:
```sh
blender -b -t 4 --factory-startup --python-exit-code 1 --python uv_pbr_pipeline/worker.py -- --fixture --size 256 --padding 4 --mode rechart --out /tmp/uvpbr-fixture
blender -b -t 3 --factory-startup --python-exit-code 1 --python tests/addon_e2e.py -- "$PWD/dist/UV_PBR_Lab_0.3.0_preview.zip" /tmp/uvpbr-fixture/game.glb /tmp/uvpbr-e2e
```
Use a separate Blender user scripts/config directory for installation tests. See [Blender installation guide](https://docs.blender.org/manual/en/4.3/editors/preferences/addons.html). Code is GPL-3.0-or-later.
