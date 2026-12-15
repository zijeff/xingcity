# 远程视频 URL 拼接与下载逻辑逆向分析报告

- **目标样本**: `com.hotgames.ik` (`v3.3.39`, `versionCode: 30339`)
- **核心分析模块**:
  - Native 层: `lib/arm64-v8a/libMyGame.so`（ELF64 ARM64，第一段 `PT_LOAD` 满足 `vaddr == file_offset`）
  - Java 层: `org.cocos2dx.lib.Cocos2dxDownloader`、`org.cocos2dx.lib.FileTaskHandler`、`org.cocos2dx.lib.Cocos2dxVideoHelper`

---

## 1. 核心发现与架构澄清

通过对 `libMyGame.so` 与 `classes.dex` 的交叉逆向分析，可明确客户端远程动画资源的底层架构特征：

1. **游戏内“远程视频”（`XZHeroVideo*` / `XZCommonVideoListCell` / `XZArmsVideoListCell`）实质上是 Spine 骨骼动画资源组，而非 `.mp4` 视频流**：
   - 尽管类名命名为 `XZHeroVideoListView`、`XZHeroVideoDownloadingView`、`XZHeroVideoPlayingView`，但在 `XZHeroVideoPlayingView::initVideo`（`0xB1DE6C`）中，客户端根据配置项的 `"video"` 字段去本地清单 `extra_res3.json` 中检索一组文件，提取其中的 **`.json`** 与 **`.atlas`** 文件（及同组的贴图、音频资源），并结合 `animation`、`plot_group`、`loop`、`duration`、`video_offset_x`、`video_offset_y`、`video_scale` 等属性，通过 **Spine `SkeletonAnimation`** 进行骨骼动画渲染与事件驱动播放。
   - 该链路**完全不经过** `Cocos2dxVideoHelper` 或 Android `VideoView`。
2. **`Cocos2dxVideoHelper` / `VideoPlayer` 仅用于本地引导/开屏 `.mp4` 播放，无远程 URL 调用**：
   - 全库扫描 `VideoPlayer::VideoPlayer()`（`0x27F4838`）交叉引用证实，全包仅有两处业务调用：
     - `XZVideo::init`（`0x22C0FD8`，对应 `BAGuide/BAGuideVideo`）：固定调用虚表 `+1712` 即 `VideoPlayer::setFileName("37wan.mp4")`（`0x27F4CD4`，向 JNI `Cocos2dxVideoHelper.setVideoUrl` 传入 `videoSource = 0` 本地资源）。
     - `XZGuideVideo::init`（`0x24FEB3C`，对应 `BAGuide/XZGuideVideo`）：同样调用虚表 `+1712` 即 `VideoPlayer::setFileName`（`videoSource = 0`）。
   - 支持远程 HTTP/HTTPS 流媒体播放的 `VideoPlayer::setURL`（`0x27F4DF0`，虚表 `+1728`，`videoSource = 1`）在 `libMyGame.so` 中**没有任何调用者**。

---

## 2. 端到端调用链路

全客户端共有 **3 个 UI 列表入口**触发远程“视频”（Spine 资源组）校验与下载，最终全部收敛至 `XZHeroVideoDownloadingView` 与 `Cocos2dxDownloader`：

```mermaid
flowchart TD
    subgraph UI["UI 触发入口 (3 处 RTTI 确认)"]
        E1["XZHeroVideoListCell::onTouchEnded<br/>0xAD5C44"]
        E2["XZCommonVideoListCell::onTouchEnded<br/>0x103DE3C (lambda 0x1343828)"]
        E3["XZArmsVideoListCell::onTouchEnded<br/>0x1361874 (lambda 0x1CF360C)"]
    end

    E1 & E2 & E3 --> V1["ExtraRes__verifyGroupIntegrity<br/>0xAD72A0 (校验文件存在 + size + MD5)"]
    V1 -- "全部通过" --> P0["检查冷却 video_CD_time<br/>0xAD7F98"]
    P0 --> P1["XZHeroVideoPlayingView::initVideo & play<br/>0xB1DE6C / 0xB1EFF0 (Spine 骨骼动画播放)"]

    V1 -- "缺失或校验失败" --> R1["ExtraRes__removeGroupLocalFiles<br/>0xAD7584 (清理 extra_res2/ 下旧文件)"]
    R1 --> D0["弹窗确认下载体积 (KB)<br/>文案 ID: 10097208 / 10097209"]
    D0 --> D1["XZHeroVideoDownloadingView::create & init<br/>0xB21530 / 0xB21624"]
    D1 --> D2["XZHeroVideoDownloadingView::download<br/>0xB21F20 (解析 extra_res3.json + 拼接 CDN URL)"]
    D2 --> D3["Downloader::createDownloadFileTask<br/>0x2808548 -> DownloaderAndroid::createCoTask 0x2809364"]
    D3 -- "JNI: createTask" --> J1["Cocos2dxDownloader.createTask<br/>AsyncHttpClient + FileTaskHandler (.tmp 临时文件)"]
    J1 -- "nativeOnProgress" --> CB1["XZHeroVideoDownloadingView::onTaskProgress<br/>0xB22D0C (Downloading: %.0f/%.0fKB [%d/%d])"]
    J1 -- "nativeOnFinish (成功)" --> CB2["XZHeroVideoDownloadingView::onFileTaskSuccess<br/>0xB22E5C -> 全部完成后触发播放回调"]
    J1 -- "nativeOnFinish (失败)" --> CB3["XZHeroVideoDownloadingView::onTaskError<br/>0xB21A3C -> confirmRetry 0xB22A50 (仅重排失败任务 0x12E5A30)"]
```

### 核心函数地址表（`lib/arm64-v8a/libMyGame.so`）

| 模块层级 | 函数符号 / 还原名称 | 虚拟地址 (`vaddr`) | 职责说明 |
| :--- | :--- | :--- | :--- |
| UI 入口 1 | `XZHeroVideoListCell__onTouchEnded` | `0xAD5C44` | 英雄约会/视频列表点击：校验解锁条件、本地完整性，触发下载 lambda `0x12DE4C4` |
| UI 入口 2 | `XZCommonVideoListCell::onTouchEnded` | `0x103DE3C` | 通用/全部视频列表点击：触发完整性校验与下载 lambda `0x1343828` |
| UI 入口 3 | `XZArmsVideoListCell::onTouchEnded` | `0x1361874` | 军械/武器视频列表点击：触发完整性校验与下载 lambda `0x1CF360C` |
| 清单解析 | `ExtraRes__getGroupItemsFromJson` | `0xAD7758` | 读取并解析 `extra_res3.json`，按组名提取 `{rel_path, size, hash, type, ob}` |
| 完整性校验 | `ExtraRes__verifyGroupIntegrity` | `0xAD72A0` | 逐文件校验本地是否存在、字节数是否等于 `size`、内容 MD5 是否等于 `hash` |
| 脏文件清理 | `ExtraRes__removeGroupLocalFiles` | `0xAD7584` | 校验失败时删除 `<writablePath>/extra_res2/` 下该组残留文件 |
| 路径管理 | `ExtraRes__getLocalExtraRes2Dir` | `0x1EB26D4` | 返回 `<FileUtils::getInstance()->getWritablePath()>/extra_res2/` |
| 路径挂载 | `HotUpdate__initSearchPathsAndManifest` | `0xA1ECBC` | 启动时将 `<writablePath>/extra_res2/` 以最高优先级（`front=true`）加入 `FileUtils` 搜索路径 |
| 路径混淆 | `AssetHash__toObfuscatedHashPath` | `0x273DEC8` | 将明文相对路径转换为 `<首字符>/<8位大写XXH32><32位大写MD5>` |
| 下载视图初始化 | `XZHeroVideoDownloadingView__init` | `0xB21624` | 初始化 UI 与 `cocos2doriginal::network::Downloader`（并发 16，超时 15s，后缀 `.tmp`） |
| URL 拼接与派发 | `XZHeroVideoDownloadingView__download` | `0xB21F20` | 拼接 `https://cdn.kowfan.xyz/images/extra_res/Android/` 与相对/混淆路径并批量建任务 |
| 下载进度回调 | `XZHeroVideoDownloadingView__onTaskProgress` | `0xB22D0C` | 汇总各子任务已收字节，格式化 `Downloading:  %.0f/%.0fKB  [%d/%d]` |
| 单文件完成回调 | `XZHeroVideoDownloadingView__onFileTaskSuccess` | `0xB22E5C` | 全部子任务成功时关闭下载层并执行完成回调；若有失败项则待全部结束后弹重试框 |
| 失败与重试 | `XZHeroVideoDownloadingView__onTaskError` / `confirmRetry` / `retryFailedTasksLambda` | `0xB21A3C` / `0xB22A50` / `0x12E5A30` | 记录失败的 `DownloadTask`（72 字节结构），弹窗确认后仅重新入队失败任务 |
| C++ 下载桥接 | `Downloader__createDownloadFileTask` / `DownloaderAndroid__createCoTask` | `0x2808548` / `0x2809364` | 校验 `srcUrl` 与 `storagePath` 非空，通过 JNI 调用 `Cocos2dxDownloader.createTask` |
| 播放渲染 | `XZHeroVideoPlayingView__initVideo` / `XZHeroVideoPlayingView__play` | `0xB1DE6C` / `0xB1EFF0` | 从 `extra_res3.json` 查找 `.json` 与 `.atlas`，创建 Spine `SkeletonAnimation` 播放 |

---

## 3. 远程 URL 拼接与路径混淆算法

远程下载 URL 在 `XZHeroVideoDownloadingView::download`（`0xB21F20`）中构造，具体分为三步：

### 3.1 固定 CDN Base URL 构造

函数入口（`0xB21F60–0xB21F84`）直接在栈上通过两次 `std::string::append` 硬编码拼接 Base URL（无动态域名替换逻辑）：

- 协议头（`0x29EC29B`）：`"https://"`（8 字节）
- 域名与目录前缀（`0x29EC2A4`）：`"cdn.kowfan.xyz/images/extra_res/Android/"`（40 字节）
- **拼接所得 Base URL**：
  https://cdn.kowfan.xyz/images/extra_res/Android/

> **与包内其他 `cdn.kowfan.xyz` 路径的区分**：
> - 热更新清单 `assets/ver.manifest` / `assets/proj.manifest`：https://cdn.kowfan.xyz/images/download_res/Android/
> - 玩家头像资源（`0x1EAE4D0` / `0x1EAE934`）：https://cdn.kowfan.xyz/slg_avatar/
> - 扩展动画/视频资源组（`0xB21F20`）：https://cdn.kowfan.xyz/images/extra_res/Android/

### 3.2 `extra_res3.json` 资源组清单解析

`ExtraRes__getGroupItemsFromJson`（`0xAD7758`）通过 `FileUtils::getInstance()->getStringFromFile("extra_res3.json")` 读取本地 JSON 清单（由 APK 基础包或热更目录提供），以配置项中的 `"video"` 字符串作为顶层 Key 查找对应的资源组对象。

资源组对象下的每个键值对表示一个子文件，键名为**逻辑相对路径** `rel_path`，值对象包含以下字段（解析后存入 64 字节 C++ 结构体）：

| JSON 字段 | C++ 结构体偏移 | 类型 | 解析规则与含义 |
| :--- | :--- | :--- | :--- |
| *(Object Key)* | `+0x00` (`std::string`) | `string` | 逻辑相对路径 `rel_path`（例如 Spine 的 `.json`、`.atlas`、`.png` 或音频路径） |
| `"size"` | `+0x30` (`int32`) | `int` | 文件预期字节大小（用于下载前总大小统计及本地完整性校验） |
| `"hash"` | `+0x18` (`std::string`) | `string` | 文件内容预期 **32 位小写 MD5** 摘要 |
| `"type"` | `+0x34` (`int32`) | `int` | 资源类型枚举（仅接受 `1`、`2`、`3`，否则置 `0`） |
| `"ob"` | `+0x38` (`bool`) | `int` -> `bool` | **路径混淆标志**：代码中执行 `is_ob = (ob == 258)`（即 `0x102` 时为 `true`，否则为 `false`） |

### 3.3 相对路径分支（明文模式 vs. `ob == 258` 哈希混淆模式）

在遍历资源组子文件时（`0xB22110–0xB221B4`）：

1. **明文路径模式（`ob != 258`，即 `is_ob == false`）**：
   - `rel_url_path = rel_path`
2. **哈希混淆模式（`ob == 258` / `0x102`，即 `is_ob == true`）**：
   - 调用 `AssetHash__toObfuscatedHashPath`（`0x273DEC8`），输入参数为明文 `rel_path`（UTF-8 字节序列，不含末尾 `\0`）：
     1. 计算 32 位 xxHash：`h1 = XXH32(rel_path, len, seed = 0)`，使用大写字符表 `0123456789ABCDEF`（`0x2B26996`）按大端半字节序格式化为 **8 位大写十六进制字符串** `XXH8`。
     2. 计算标准 MD5：`d = MD5(rel_path, len)`（调用 `md5_init` / `md5_append` / `md5_finish`），同样使用大写字符表 `0123456789ABCDEF` 格式化为 **32 位大写十六进制字符串** `MD5_32`。
     3. 取 `XXH8[0]`（第 1 个十六进制字符，`0`–`F`）作为一级分桶目录，拼接 `"/"`、`XXH8` 与 `MD5_32`（预分配长度 43 字节，有效字符 **42 字节**）：
        $$\text{rel\_url\_path} = \text{XXH8}[0] \mathbin{\Vert} \text{"/"} \mathbin{\Vert} \text{XXH8} \mathbin{\Vert} \text{MD5\_32}$$
   - *注*：该算法同时解释了 APK 包内 `assets/0`～`assets/F` 目录下 40 位大写十六进制文件名的生成机制。

### 3.4 最终远程 URL 公式

$$\text{RemoteURL} = \begin{cases} \text{"https://cdn.kowfan.xyz/images/extra\_res/Android/"} \mathbin{\Vert} \text{rel\_path}, & \text{if } \text{ob} \neq 258 \\[6pt] \text{"https://cdn.kowfan.xyz/images/extra\_res/Android/"} \mathbin{\Vert} \text{XXH8}[0] \mathbin{\Vert} \text{"/"} \mathbin{\Vert} \text{XXH8} \mathbin{\Vert} \text{MD5\_32}, & \text{if } \text{ob} = 258 \end{cases}$$

---

## 4. 本地存储路径、搜索路径挂载与完整性校验

### 4.1 本地存储目录与 `FileUtils` 自动寻址

- **本地根目录**：`ExtraRes__getLocalExtraRes2Dir`（`0x1EB26D4`）返回：
  `<FileUtils::getInstance()->getWritablePath()>/extra_res2/`（Android 设备上通常为 `/data/user/0/com.hotgames.ik/files/extra_res2/`）。
- **落盘目标路径**：在 `XZHeroVideoDownloadingView::download`（`0xB224C4–0xB2253C`）中，本地保存路径直接拼接 `rel_url_path`：
  `<writablePath>/extra_res2/<rel_url_path>`
  并在创建下载任务前调用 `ExtraRes__getParentDirectory`（`0xB20FF0`）与 `FileUtils::createDirectory`（虚表 `+224`）自动创建父目录（如 `extra_res2/C/`）。
- **透明加载原理**：应用启动初始化函数 `HotUpdate__initSearchPathsAndManifest`（`0xA1ECBC`）第一时间将 `<writablePath>/extra_res2/` 以 `front = true` 注册进 `FileUtils::addSearchPath`（`0x273C1E8`）。由于引擎底层 `FileUtils` 寻址自带 `AssetHash__toObfuscatedHashPath` 映射能力，后续 `XZHeroVideoPlayingView::initVideo` 只需传入明文 `rel_path`，即可透明命中 `extra_res2/<X>/<40位HEX>`。

### 4.2 下载前完整性校验（`ExtraRes__verifyGroupIntegrity` @ `0xAD72A0`）

每次用户在列表中点击条目时，先执行 `ExtraRes__verifyGroupIntegrity`（`0xAD72A0`）：

1. 若 `extra_res3.json` 中查不到该组（返回空 vector），打印断言日志并返回 `false`。
2. 遍历组内所有子项：
   - 调用 `FileUtils::isFileExist(item.rel_path)`（虚表 `+200`）确认文件存在；
   - 调用 `FileUtils::getDataFromFile(item.rel_path)`（虚表 `+40`）读取全部字节，检查 `data.size == item.size`；
   - 若 `item.size > 0`，调用 `HashHelper__computeDigest_19BE6F0`（`0x19BE6F0`，标准 MD5，IV 位于 `0x2A27B80`: `0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476`）和 `HashHelper__toLowerHexString`（`0x19BFC7C`，字符表 `0x2A8BFD5`: `0123456789abcdef`）生成 **32 位小写 MD5**，与 `item.hash` 逐字节比对。
3. **任一子文件缺失或大小/MD5 不一致**：
   - 立即返回 `false`；
   - 调用方随即执行 `ExtraRes__removeGroupLocalFiles`（`0xAD7584`）清理该组在 `extra_res2/` 下的本地文件，调用 `ExtraRes__calcGroupTotalSize`（`0xB211EC`）计算总下载体积（字节转 KB），弹出确认框后启动 `XZHeroVideoDownloadingView`。

---

## 5. 下载执行器与 JNI / Java HTTP 实现细节

### 5.1 Native 层 `cocos2doriginal::network::Downloader` 配置与去重

1. **DownloaderHints 参数**（`XZHeroVideoDownloadingView::init`，`0xB21624`）：
   - `countOfMaxProcessingTasks = 16`（`v30` 低 32 位 `0x10`）
   - `timeoutInSeconds = 15`（`v30` 高 32 位 `0x0F`）
   - `tempFileNameSuffix = ".tmp"`（`v31 = 0x706D742E08LL`，libc++ SSO 短字符串 `".tmp"`）
2. **同批次去重与任务派发**（`XZHeroVideoDownloadingView::download`，`0xB21F20`）：
   - 使用内部 `std::unordered_map<std::string, double>`（偏移 `+1088`）以 `rel_url_path` 作为 `identifier` 记录每个子任务的实时已下载字节数并去重。
   - 调用 `Downloader::createDownloadFileTask(downloader, srcUrl, storagePath, identifier)`（`0x2808548`）-> `DownloaderAndroid::createCoTask`（`0x2809364`），分配递增整型 `taskId`（全局变量 `dword_34C8C10`），通过 JNI 静态调用 `org/cocos2dx/lib/Cocos2dxDownloader.createTask`。

### 5.2 Java 层 `Cocos2dxDownloader` 与 `FileTaskHandler`

结合 JADX 反编译的 `org.cocos2dx.lib.Cocos2dxDownloader` 与 `org.cocos2dx.lib.FileTaskHandler`：

- **HTTP 客户端**：基于 `com.loopj.android.http.AsyncHttpClient`（底层 `cz.msebera.android.httpclient`），开启重定向 `setEnableRedirects(true)`，超时 `15 * 1000 ms`，并将 `SSLException.class` 注册进 `AsyncHttpClient.allowRetryExceptionClass` 自动重试白名单。
- **并发队列控制**：Java 层维护 `_taskQueue` 与 `_runningTaskCount`，同时运行上限为 `_countOfMaxProcessingTasks = 16`。
- **临时文件处理（不支持 HTTP `Range` 断点续传）**：
  - 在 `Cocos2dxDownloader.createTask`（第 157–185 行）中，创建临时文件 `<storagePath>.tmp`。
  - 若 `<storagePath>.tmp` 已存在且长度 `> 0`，代码使用 `new PrintWriter(tempFile)` 写入 `""` **直接清空已有临时文件**，随后调用 `_httpClient.get(activity, url, null, null, taskHandler)` 发起全量 `GET` 请求（无 `Range` 头）。
- **落盘重命名**：
  - 下载完成后，在 `FileTaskHandler.onSuccess`（第 55–79 行）中：若目标 `_finalFile` 已存在则先 `delete()`，再调用 `getTargetFile().renameTo(this._finalFile)` 将 `.tmp` 原子重命名为正式文件，最后通过 `Cocos2dxHelper.runOnGLThread` 回调 JNI `nativeOnFinish(id, taskId, 0, null, null)`。

### 5.3 进度展示与失败增量重试

- **进度刷新**（`XZHeroVideoDownloadingView::onTaskProgress` @ `0xB22D0C`）：
  每次回调遍历 `+1104` 任务链表累加总已下载字节，乘以 `1/1024`（`0.0009765625`）更新 UI 文本：
  `Downloading:  %.0f/%.0fKB  [%d/%d]`（已完成文件数 + 1 / 总任务数）。
- **失败收集与增量重试**（`onTaskError` @ `0xB21A3C` -> `confirmRetry` @ `0xB22A50` -> `XZHeroVideoDownloadingView__retryFailedTasksLambda` @ `0x12E5A30`）：
  - 单文件下载失败不会立即中断其余并发任务，而是将该 `DownloadTask`（72 字节：`identifier` + `srcUrl` + `storagePath`）压入失败队列（`this + 1152`），错误信息写入哈希表（`this + 1176`）。
  - 当 `成功数 + 失败数 >= 总任务数` 时，若有失败项则调用 `confirmRetry` 弹出错误重试对话框；用户点击确认后执行 `0x12E5A30`，**仅将失败队列中的 `DownloadTask` 重新提交给 `Downloader::createDownloadFileTask`**，已成功的子文件不会重复下载。
  - 当 `成功数 >= 总任务数` 时（`onFileTaskSuccess` @ `0xB22E5C`），关闭下载遮罩层并执行外部传入的完成回调，直接进入 `XZHeroVideoPlayingView` 播放。

---

## 6. 对应算法实现与后续文档

- 混淆路径推导实现：[tools/hashpath.py](../tools/hashpath.py)
- `zbobv1` 资源容器编解码：[tools/zbob.py](../tools/zbob.py)
- 离线枚举与并发拉取验证：[03-extra-res-enumeration.md](./03-extra-res-enumeration.md)
