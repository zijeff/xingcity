# `extra_res` Spine 离线渲染管线与局限分析

> [!NOTE]
> 本文档及 [explorations/spine-render/](../explorations/spine-render/) 记录的是针对远程 Spine 资源的**本地离线渲染技术探索**：在完成远程资源解密拉取后，通过无头浏览器 WebGL 运行时将骨骼动画批量离线渲染为 MP4 视频。实测验证表明，离线渲染方案存在**画面比例/视口适配失真**与**缺失客户端运行时事件音效**两项固有局限，最终工程实现以 [04-in-game-native-unlock.md](./04-in-game-native-unlock.md) 的客户端原生解锁方案为准。

- **技术目标**：将解码后的 `extra_res` Spine 素材（`.json` + `.atlas` + `.png`）在脱离游戏客户端的环境下批量合成为标准 H.264 MP4 视频
- **输出产物**：`<组名>.<a1..a4>.mp4` 及静态 HTML 预览索引页

## 1. 技术选型与后端演进

| 组件 | 选择 | 原因 |
| --- | --- | --- |
| 运行时 | `spine-webgl 3.7`（随仓库保存在 `explorations/spine-render/webgl/spine-webgl-3.7.js`） | 3.4/3.5/3.6 数据均可加载；4.x 与 3.8 分支的 skin 解析已改为数组格式，不兼容本批数据 |
| 渲染后端 | **无头 Chromium（Playwright）+ WebGL** | Canvas 2D 三角形后端在复杂网格蒙皮（全量共 10,869 个 mesh 附件）上存在仿射变换求解退化导致局部网格缺画、三角面片接缝明显，且不支持混合模式与 clipping 裁剪蒙版；采用 WebGL 后端可完整还原骨骼蒙皮与混合渲染 |
| 编码器 | `@ffmpeg-installer/ffmpeg` | 管道输入 RGBA 原始帧，输出 H.264 High / `yuv420p` / `crf 20` / `faststart` |

## 2. 渲染管线与图集修复细节

```text
<组>.atlas + <组>-*.png  →  TextureAtlas + 孤儿区域名修复 / 死附件剔除
<组>.json                →  SkeletonJson → Skeleton + AnimationState
                         →  逐帧 state.update / apply / updateWorldTransform
                         →  无头浏览器 WebGL 离屏绘制 → 帧数据经管道送入 ffmpeg → MP4
```

关键处理点：

1. **图集区域名修复**：部分图集中的区域（region）命名丢失了递增序号——例如 `dragon1_memory2.atlas` 中存在 7 个同名 `jy` 区域与 4 个同名 `yt` 区域，而骨骼 JSON 中实际引用 `jy_01`～`jy_07`、`yt_01`～`yt_05`。加载前按「像素尺寸精确匹配 → 去序号基名近似匹配」策略将孤儿区域重映射至目标附件名，共自动修复 29 处（涉及 7 个资源组）。
2. **死附件剔除**：另有 2 处附件缺失对应图集区域且在全部动画时间轴中均未被引用，构建 `SkeletonData` 前直接从 skin 表中剔除，避免 `spine-webgl` 在解析期抛出未找到区域异常。
3. **偶数尺寸对齐**：`libx264 + yuv420p` 要求宽高为偶数，输出高度自动向上取偶。

## 3. 配置表相机参数解析

客户端将各动画组的镜头缩放与偏移参数定义在 `ItemSpec` 配置表中（XML 格式，按类别分散在 4 个哈希资源文件内，提取汇总见 [memory_camera.csv](../explorations/spine-render/memory_camera.csv)）：

| 类别 | 条目数 |
| --- | --- |
| `HeroMemorySpine` | 308 |
| `DragonMemorySpine` | 20 |
| `SoldierMemorySpine` | 22 |
| `ActivityMemorySpine` | 3 |

`XZHeroVideoPlayingView::initVideo`（`0xB1DE6C`）在客户端内的应用方式：

```c
setPositionX(node, screenWidth / 2 + video_offset_x);
setPositionY(node, video_offset_y);   // 默认 0：底部锚点
setScale(node, video_scale);
```

离线渲染时按假定设计分辨率（`640×1136`）换算 `scale = video_scale × 输出宽 / 设计宽`；无配置条目时回退到 24 采样包围盒自适应。

## 4. 离线渲染复现命令

前置条件：已通过 `python3 tools/fetch_extra_res.py --inventory data/inventory_live.csv --dest remote/extra_res/live` 拉取解密素材。

```bash
cd explorations/spine-render
npm ci
npx playwright install chromium

# 单段 WebGL 渲染
node webgl_render.cjs \
  --group General/HeroMemorySpine/general_71_memory1 \
  --anim a1 --width 480 --fps 24 \
  --out ../../cg/general_71_memory1.a1.mp4

# 批量 WebGL 渲染（带相机参数表）并生成预览页
node webgl_batch.cjs \
  --camera memory_camera.csv \
  --out ../../cg --width 480 --fps 24 --jobs 4
python3 build_anim_index.py ../../cg
```

## 5. 方案局限性分析

对全量 263 个有效资源组（共 1,052 段 `a1`–`a4` MP4）的输出画面与客户端实际表现进行对比验证后，确认离线渲染方案存在两项无法仅凭远程 Spine 资源包解决的固有缺陷：

1. **画面比例与视口裁剪失真**：
   - 离线渲染只能基于假定的固定设计分辨率（如 `640×1136` 与 `750×1334` 之间存在约 15% 的缩放差）或几何包围盒推导画布尺寸；
   - 游戏客户端实际运行时结合了动态屏幕宽高适配、UI 容器视口裁剪与分段镜头逻辑，离线导出的固定画布在部分资源组上会出现人物比例偏大/偏小、边缘穿帮或构图偏移。
2. **音效与配音完全缺失**：
   - `extra_res` 远程资源组内**仅包含图形与骨骼数据**（`.json`、`.atlas`、`.png`），不含任何音频文件；
   - 剧情配音与动作音效内置于客户端基础包/热更音频资源中，由游戏引擎在播放 Spine 动画时通过事件与剧情配置（`plot_group`）实时触发，因此离线渲染产出的全部视频均为无声画面。

**结论**：离线渲染仅适合作为批量快速审阅贴图/骨骼内容的辅助手段；要获得**准确画面比例 + 完整配音音效**的体验，最佳路径是在客户端原生引擎内解除锁定限制并注入原始 `extra_res2` 资源（详见最终方案 [04-in-game-native-unlock.md](./04-in-game-native-unlock.md)）。
