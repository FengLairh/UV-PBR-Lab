# 游戏资产 UV 双路线制作与验收规范
适用范围：已有贴图的 AI 3D 网格，目标是实际游戏引擎资产。规范不是通用面数、贴图尺寸或 padding 排名表。硬表面道具、模块化场景、可变形角色分别建档。

## 1. 三种输入，三条处理原则
- **拓扑、老缝和岛形均已认可**：去掉错误重叠，校准密度和方向，再 pack；不要重投射已知的同面数据。换 UV 后保留源 UV，按同一三角形重采样，法线转换到新切线空间。
- **拓扑健康，老 UV 不可用**：显式标保护区与候选缝，重新生成岛，检查岛内折叠/自叠，最后 pack。UV 参数化和装箱是两项不同工作，后者救不了前者。
- **拓扑本身不健康**：道具有条件重建；角色先匹配可蒙皮的拓扑。高模/原贴图只读。跨拓扑用投影并记录命中部件、射线失败、遮挡风险和人工修正。

## 2. 场景与道具：先按用途选 UV，再按部件切
| 用途 | UV 选择 | 具体制作 |
|---|---|---|
| 墙地顶、连续模块表面 | 平铺，保世界尺度和方向，允许设计内超 0–1 | 重复材质纹理；模块拼接时砖缝和纹理方向要衔接。独特脏污或编号独立通过 decal/遮罩处理。 |
| 门框、栏杆、梁和连续饰边 | Trim Sheet，共用标准带宽 | 条带沿长度方向走，拐角/接头定位置，端盖独立。重复同一条带是有意复用，不是 UV 错误。 |
| 英雄道具、角色看到的精细交互件 | 独占 UV，或独占区域与重复材质混用 | 保住屏幕、刻度、铭牌的连续性和方向；可维护的主面优先，不用全局平均密度压缩显示区域。 |
| 烘焙静态光的建筑和道具 | 独立 Lightmap UV（引擎通道名可能写 UV2） | 0–1 独占，无叠、无越界。按实际最小光照贴图分辨率、导入器和引擎所需间隔；不能拿纹理图集膨胀数值代替。 |

扫描仪分缝表：
- **屏幕和表盘**：不穿文字与刻线；平面先整岛并保持方向。屏幕壳/玻璃若确属不同表面，要分投影组。近景优先覆盖并用 MIP 实查清晰度。
- **外壳、面板**：优先装配缝、底和背；同色、同一个高光主面的脸尽量连续。真正硬法线断边需要 UV 分离以便切线法线烘焙；UV 分缝本身不要求都变硬法线。
- **把手**：内侧纵向一缝，端盖/连接座另切；检查把手与外壳之间的薄间隙不串烘。
- **旋钮**：圆周展开，把起止缝放背侧，正面圆盘的刻度保持整岛；中轴/表面不要用同一个宽 cage。
- 资产不必因烘焙分成多材质：`bake_group` 独立于 `render_material`。正常法线投影默认隔离组；接触 AO 如果确实需要可以另走允许跨组的流程，不把光照/阴影烘进 Base Color。
- 近景主道具没有固定全行业 1K/2K；从最大屏幕投影、字的最小像素宽度和平台预算倒推。定量可用 `sqrt(UV面积×贴图宽×高 / 世界面积)` 得线性密度；加一倍线密度约需四倍面积。远景退化、LOD 换挡、压缩、图块 padding 同 padding 后的可用面积一起验收。

## 3. 可变形角色：先保拓扑与表演，再按部位拆
| 部位 | 分缝/独占规则 | 动态验收 |
|---|---|---|
| 头脸 | 后脑、后颈和发线遮挡优先；脸正面、眼睑、唇线、面纹为保护区。嘴腔、牙齿、眼球按遮挡和材质需要分面/分烘焙组 | 眨眼、张口、极限口型、转眼、表情混合和近镜头；别让眼白/牙/嘴腔互相投到皮肤 |
| 四肢关节 | 低可见侧纵缝。纵缝可以跨过肘膝；避免在可见弯折带横切并生成折痕上的贴图边界 | 屈肘膝、扭肩髋、跑跳/持物；看皮肤和衣纹在角色表演中有无缝线显现 |
| 手和指 | 手两侧分掌/背，指侧和指缝按细度定。指尖关节中线、掌纹、指甲分界按需求保形 | 握拳、张手、拇指根扭转；近距离比较接缝与投影误差 |
| 衣物/配饰/毛发 | 沿真实裁片、包边、里衬或遮挡开缝；保布纹经纬、徽记和不对称刺绣。发片/布层不许被体素焊到皮肤 | 摆臂、扭动、双层遮挡、Alpha mip、纹理方向和近景 |
| 对称道具或身体区域 | 可节省 texels，但只对明确左右共用的部分。伤痕、字样、差异性磨损、动态材质蒙版需独占 | 镜像符号和法线方向；烘焙阶段不可两侧写同一批 texels |

- **拓扑**：已有绑定，保权重、骨骼、变形目标、UV1+ 和局部空间。导出因 UV 拆分产生重复顶点时，检查同源顶点的变形数据，不只比顶点数。未绑定的 AI 角色先用标准头/体模板或人工批准的低模，匹配关节环线、眼唇轮廓和手指拓扑。不能把静态体素路线设为角色默认。
- **密度**：脸、手、身体的优先级按游戏最近镜头和作品卖点。Dota 2 Workshop 有“脸至少占身体 UV 的 25%”的特定产品规格，不外推为所有游戏要求。脸/身体是否分贴图空间，取决于相机、换装、表情贴图、带宽与材质预算，不默认 UDIM。部件头像/写真与移动端战斗相机分开订预算。
- **法线和变形**：在烘焙和引擎锁同一最终三角对角、法线、切线算法及镜像切线符号。备份源 GLB；确认原切线不可信时标为待重建，不静默沿用。用同样的 pose、镜头、灯和材质测试 LOD 与远景。不要把正常蒙皮形变算成新 UV 人为拉伸；评价的是接缝、连续性和局部图案。

## 4. 共享 PBR 与可量化门禁
1. 先查源拓扑、材质分配、UV 岛、重叠白名单、骨骼和几何变化风险。每个 UV 集按用途指定，不能把 Lightmap UV 覆盖。
2. 参数化：保护区无穿缝，分区报密度 P10/P50/P90、方向拉伸（局部映射 Jacobian 的奇异值比）、岛面积/最窄宽度和越界。面积大不代表最细一条边有足够像素。用三角形相交同时区分岛内/岛间；不要把共享边当叠岛或把 1K 像素抽样当全精度。
3. 打包：记录图集数量、利用率、最窄缝；约每下降一级 mip，已有缝宽减半只是工程估计，压缩/滤波/边缘形状用实际 mip 验证。记录导出 UV 分割引入的额外渲染顶点；多图集和材质槽另审预算。
4. 烘焙：颜色与发光的 RGB 按 sRGB 交付；法线、ORM 和 Alpha 数据按线性处理。切线法线重烘，粗糙度与 Smoothness 转换不能省略。用同部件 ID 替代“只统计射线命中率”，漏点、命中错件和串色分别标记。源没有 AO/发光不能生成后冒充源材质。
5. 目标引擎：静态道具至少近/中/远、LOD、相同光照下多机位与实际压缩；角色再加极限 pose 和动态材质。只有引擎读入成功不等于可以进游戏。

生产输入建议：`profile`、`surface_role`、`protected_faces`、`preferred_seams`、`bake_group`、`material_id`、`density_weight`、`mirror_policy`、`texture_uv_slot`、`lightmap_uv_slot`、`pose_checks`、`min_target_mip`。前端让美术只标少数锚点或明确边界；算法从遮挡、曲率、连通、材质和拓扑扩大候选，不想靠逐面手选或无约束全自动。

## 5. 公开生产资料与官网
- Insomniac《Sunset Overdrive》[GDC The Ultimate Trim](https://media.gdcvault.com/gdc2015/presentations/Olsen_Morten_TheUltimateTrim.pdf)：标准化 trim、平铺和跨资产复用的公开生产经验。
- Epic [Understanding Lightmapping](https://dev.epicgames.com/documentation/unreal-engine/understanding-lightmapping-in-unreal-engine) 与 [Generating Lightmap UVs](https://dev.epicgames.com/documentation/unreal-engine/generating-lightmap-uvs-in-unreal-engine)：连续光照表面、分辨率间距、自动光照 UV 重打包不替代拆缝。
- Autodesk [Maya 角色 UV 实例](https://help.autodesk.com/cloudhelp/2020/ENU/Maya-GettingStarted/files/GUID-2F80AA9F-7CF5-483F-9B04-DEAB9B8FCD8A.htm)：后脑、腕线、唇内缘和手侧实际切缝示例。
- Naughty Dog [Uncharted 2 Character Pipeline](https://media.gdcvault.com/gdc10/slides/simantov_judd_uncharted2_character_pipeline.pdf)：标准头模与权重/UV 复用生产实践。Valve [Dota 2 Item UV Mapping](https://help.steampowered.com/en/faqs/view/33BE-0778-61E9-6270)：案例约束，不是全平台预算。
- Epic [MetaHuman Skin Material Tools](https://dev.epicgames.com/documentation/metahuman/skin-material-tools) 与 [Skeletal Mesh LODs](https://dev.epicgames.com/documentation/unreal-engine/skeletal-mesh-lods-in-unreal-engine)：面部贴图预算示例、LOD 变形和 UV 边界权重。
- Adobe [Matching by Name](https://experienceleague.adobe.com/en/docs/substance-3d/bakers/features/matching-by-name) 与 [Mesh Map Settings](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/baking/mesh-map-settings)：按部件投影、cage 和 dilation。是做法证据，原型不依赖 Adobe。
- [xatlas](https://github.com/jpcy/xatlas)：后端候选。已批准 UV 用 AddUvMesh 打包，分组可用 faceMaterialData，不要把 hint 当锁缝。[glTF 规范](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html) 与 [MikkTSpace](https://github.com/mmikk/MikkTSpace/blob/master/mikktspace.h)：切线/H handedness 和 PBR。

## 6. 本次实测
在上一轮已重建的混元扫描仪流程上保持输入、约 1.6 万三角目标、1K 图集与源 PBR 投影相同。比较 Blender Smart Project 与新增的“主轴投影 + 按邻接分岛”基线。第三组缩小填边参数只是诊断，不是新发布规格。

| 扫描仪方案 | 岛数 | 栅格使用率 | 非零面积相交对 | 其中同岛 | 同岛面积占全部相交对面积 |
|---|---:|---:|---:|---:|---:|
| Smart 62°（上一轮保留候选） | 2,365 | 46.64% | 215 | 186 | 约 99.98% |
| 主轴基线，8 px 烘焙外扩参数 | 2,347 | 0.11% | 166 | 166 | 100% |
| 主轴基线，4 px 烘焙外扩参数 | 2,347 | 12.64% | 181 | 181 | 100% |

相交用多边形裁剪去掉共享边，忽略面积 ≤1e-11（UV 面积单位）。面积是相交对的加总，不是交叠并集。栅格使用率按 1K 像素中心抽样。主轴方案栅格可出现“0 个重叠采样点”但仍有亚像素相交；8px 档所有有效内容被挤得太小。不能因“没有跨岛相交”而放行。主轴法不理解零件语义；未做完整远景渲染或引擎验收。**这说明优先修岛内折叠、限制图表几何，而不是继续增 padding。** 下一次固定体素低模，给现有几何标屏幕/壳/把手/旋钮，按部件保留边界；优先解决 5 大碰撞对，再考虑全量布缝，检查文字与活跃 mip。相交脚本已内附；换多张图时要按图集分别跑。

**角色真实输入检查**：混元实测资料中的原始角色 GLB 有 1,983,398 三角，约 19,718 个按 glTF 索引边连通统计的 UV 区块，651 个 UV 面积退化，没有绑定。索引法会把不同法线造成的渲染分裂也视作断开，不等于美术 DCC 的人工岛数。真实角色未自动重拓扑、未宣称变形合格。

**角色动态样件**：用同网格同权重的一段 640 三角袖管，在 Blender 跑了两骨骼 0°/90°/135°，只改切缝。纵缝方案 1 岛，弯折带横切边 0；加肘环缝方案 2 岛、16 条横切边。两者的几何形变统计完全相同；90° 弯折区三角面积相对绑定姿势约 P05=0.50、P95=1.54。环缝不是造成形变的原因，但把烘焙/纹理边界放在高变形带会增加风险。此为位置敏感的几何/骨骼验证，不等同于真实人物贴图、缝线画质与引擎 pose 验收。附 Blender 文件的两个 UV 层及重跑脚本。

复现：以 v0.1 的 `qa_uv.py` 评估 `repack_prop_v02.py` 输出；向 `exact_triangle_overlap.py` 传该输出的 mapping.json。角色样件用 Blender 后台执行 `character_seam_fixture.py -- <空输出目录>`。下阶段建议先做定向分区的扫描仪和有批准低模的完整角色，再做编辑器界面；不在这两个基线未过时集成到生成器。
