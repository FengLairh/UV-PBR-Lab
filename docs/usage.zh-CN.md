# UV PBR Lab 图解操作指南

适用 **UV PBR Lab 0.3.0 预览版**。截图在 Blender 4.3.2 中使用自产方块测试件拍摄。以下使用的是插件面板上的英文按钮名称。

## 1. 安装和打开面板

在 Blender 选择 **Edit → Preferences → Add-ons**，右上菜单点 **Install from Disk**。选择 `UV_PBR_Lab_0.3.0_preview.zip`，不要选源码包。勾选 **UV PBR Lab**。回到 3D 视图，鼠标移到视图内按 **N**，切到 **UV PBR** 标签。

![Blender 偏好设置内的 UV PBR Lab 插件](screenshots/01-installed.png)

只有仓库源码时，先在仓库根目录运行 `python build_zip.py`，安装包会生成在 `dist/`。GitHub 的 **Download ZIP** 下载的是源码，不能直接作为安装包。

## 2. 道具：在副本上准备 UV

1. 选中静态道具，在 **Object Mode** 确认当前 UV 层是原贴图使用的那套。
2. **Asset** 选 **Static prop**。原分岛能用时选 **Repack active UV**；需要重切时，先用 Blender 的 **UV → Mark Seam** 标好边，再选 **Unwrap marked seams**。
3. 点击 **Prepare UV Copy**。插件创建 `_UVprep` 副本，新 UV 层为 `UV_GAME`。旧 UV 和原文件不变，准备阶段仍用原 UV 预览材质。

![静态道具模式与 Prepare UV Copy](screenshots/02-prop-workflow.png)

### 保护屏幕、铭牌等主表面

选中副本，按 **Tab** 进入 Edit Mode，再按 **3** 切面选择。选中要保持连续的一片面，点击 **Protect Faces + Mark Boundary**：它会保护这些面并把外边标为缝。如果区域内已有切缝，先用 **Clear Seam** 手工清掉。回 Object Mode 点 **Rebuild UV Copy From Source UV**，得到按新缝重展的另一个副本。

![在 Edit Mode 保护选中的面并标记边界](screenshots/03-protected-region.png)

## 3. 检查 UV，再回烘贴图

1. **UV layout policy** 选 **Unique 0–1 / lightmap**，点 **Audit Active UV**。面板显示重叠三角对、零面积、越界统计；点 **Open Last Output Folder** 查 `uv_audit.json`。对平铺、Trim Sheet 或故意叠岛，选 **Tiled / trim / intentional stacks**；这个模式跳过重叠检查，不能作为独占回烘合格的凭据。
2. 修完非预期重叠、退化和越界后，设 **Output folder / Atlas / Bake padding**。透明材质还须选 **Surface alpha**，使用 **Mask** 时核对阈值。
3. 对准备好的静态副本点 **Bake Prepared Prop**。它在后台跑；按 **Esc** 可取消。任务完成后从 **Open Last Output Folder → output** 取 `game.glb`、贴图和报告。若只拿到 GLB 文件，也可直接使用 **Static source GLB → Process Static GLB** 入口。
4. **Candidate exported** 表示产物已生成，不表示可直接发布。回目标引擎确认 PBR 通道、接缝、文字和压缩后的远景 mip。

![UV 检查结果与输出文件夹入口](screenshots/04-uv-audit.png)

![静态网格回烘完成后显示 Candidate exported](screenshots/05-pbr-output.png)

## 4. 角色：保留骨骼和形态键

1. **Asset** 选 **Character**，对已确定拓扑和绑定的网格做 **Prepare UV Copy**。别用静态道具的体素/减面选项替代角色。
2. UV 检查完成后点击 **Bake Character Rest Material**。这只对绑定姿势的静态副本烘焙，生成的 `material_carrier.glb` **只是材质载体，不是角色文件**。
3. 选回对应的准备副本，点 **Apply Last Rest Bake to Character Copy**。插件校验网格和 UV 是否匹配，把材质应用到保留骨骼、权重和形态键的另一个副本。重新选了资产、改了 UV 或切换了最近一次任务时，要先重新烘焙。
4. 在 Blender 验收开口、握拳、屈肘和近景接缝；通过后再按项目流程导出动画角色。不支持自动重拓扑、多材质角色或非 Armature 修改器套用到当前角色回烘。

![Character 面板的绑定姿势回烘与应用按钮](screenshots/06-character-controls.png)

此截图只用于定位 Character 按钮；底部状态仍来自上一步的道具任务。

## 常见问题

- **看不到标签**：先确认 Add-ons 已启用插件，然后在 3D 视图里按 N，不是在属性编辑器里找。
- **Bake 不开始或失败**：从 **Open Last Output Folder** 看 `errors.log`。检查源纹理路径、材质节点、独占 UV 及当前版本的单标准材质限制。
- **大模型要减面吗？** 只有静态实体的预览候选才考虑 **Experimental static proxy**。薄层、开口壳和绑定角色不要直接套用。
- **更多规格**：[场景道具与角色 UV 制作标准](production-uv-guide.zh-CN.md) · [兼容范围与构建](../README.md)。
