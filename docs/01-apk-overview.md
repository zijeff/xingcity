# APK 基础包静态分析概览

- **目标样本**：`com.hotgames.ik`（`v3.3.39` / `versionCode: 30339`）
- **分析范围**：APK 基础元信息、签名与加固识别、引擎与目录结构梳理、权限与组件暴露面核查，以及客户端动画与远程扩展资源（Spine 资源组）的底层存储架构定位（协议细节见 [02-remote-res-protocol.md](./02-remote-res-protocol.md)）。

## 1. 文件与基础属性

| 属性 | 值 |
| --- | --- |
| 文件大小 | 230,078,865 字节（约 219 MB），共 6,065 个 ZIP 条目 |
| SHA-256 | `1952d3e463f2ebf3a94f4d76fe9649bb252eb6a8bb804e58e66c492c84d662f6` |
| MD5 | `643d164762e7624c3b2f63b38c4c7505` |
| 包名 | `com.hotgames.ik` |
| 版本 | `3.3.39`（`versionCode: 30339`） |
| SDK 版本 | `minSdk: 23`（Android 6.0） / `targetSdk: 33`（Android 13） / `compileSdk: 34` |
| Application 类 | `com.xizegame.zombie.WasteLandApplication` |
| 签名方案 | v1（`META-INF/CERT.RSA`）+ APK Signing Block（v2/v3） |
| 签名证书 | `Subject / Issuer: /O=xize`，有效期 `2019-08-06` 至 `2044-07-30` |
| 证书 SHA-256 | `D9:13:E5:27:B6:34:D5:7D:57:38:72:59:15:13:83:A5:FC:0D:D1:12:2B:D8:5F:D8:F6:B2:EA:D0:D9:AA:CA:84` |
| 加固状态 | 未检测到常见第三方商业壳，为标准单 DEX 结构（`classes.dex`，6.67 MB，5,772 个类） |

## 2. 技术栈与目录结构

- **游戏引擎**：Cocos2d-x 3.x（`org.cocos2dx.lib`，`assets/ver.manifest` 中 `engineVersion: "3.x"`）。
- **原生库（`lib/`，未压缩共 86.70 MB）**：
  - `lib/arm64-v8a/libMyGame.so`（52.56 MB，64 位 ELF，已 strip，无 `.symtab` 与 `.debug_info`，保留 `.dynsym`）
  - `lib/armeabi-v7a/libMyGame.so`（34.14 MB）
- **资源目录（`assets/`，5,529 个文件，未压缩 262.46 MB）**：
  - `assets/0`–`assets/F`：5,157 个无扩展名的 40 位十六进制哈希文件，单文件最大 3.55 MB，抽样文件头为非标准魔数（如 `6b600834...`、`d80c1042...`、`aaa86176...`），表明经过自定义编码或加密处理。
  - `assets/c3x/`：22 个文件，含 15 个未加密 `.c3b` 3D 模型与骨骼动画文件。
  - `assets/exchange_icon/`：342 个图标文件。
  - 地图与清单配置：`WorldMap1.tmx`、`ACWorldMap.tmx`、`BAWorldmap.tmx`、`cloud2.tmx`、`ver.manifest`、`proj.manifest`（版本号 `30339.1.0`，热更新地址指向 `https://cdn.kowfan.xyz/images/download_res/Android/`）、`ecchigamer_domain_v1.txt`（多组 config/login 域名与支付域名）。
- **Java/Kotlin 层及第三方 SDK（`classes.dex`）**：
  - 业务与渠道封装：`com.xizegame.zombie`（115 类）、`games.coresdk`（账号认证、支付、DeepLink、WebView）
  - 网络与通信：SmartFoxServer 2X 客户端（`sfs2x.client.requests`）、Netty（`org.jboss.netty`，515 类）、OkHttp3 + Okio、`com.loopj.android`
  - 归因与统计：Adjust SDK（`com.adjust.sdk`，189 类）、Mixpanel（`com.mixpanel.android`，58 类）
  - 其他：Apache Commons（878 类）、uCrop 图片裁剪（`com.yalantis.ucrop`，88 类）、AndroidX / Kotlin 运行时；存在 `j0`、`x` 等短包名混淆。

## 3. 权限、组件与安全配置观察

- **权限（共 7 项）**：
  - `android.permission.INTERNET`
  - `android.permission.ACCESS_NETWORK_STATE`
  - `android.permission.READ_PHONE_STATE`
  - `android.permission.ACCESS_WIFI_STATE`
  - `android.permission.CHANGE_WIFI_STATE`
  - `com.google.android.finsky.permission.BIND_GET_INSTALL_REFERRER_SERVICE`
  - `android.permission.VIBRATE`
- **组件暴露面**：共注册 8 个 Activity（无 Service、Receiver、Provider）。
  - 显式导出（`exported=true`）：`com.xizegame.zombie.ZombieActivityIK`、`games.coresdk.activity.DeepLinkActivity`
  - 显式非导出（`exported=false`）：`com.xizegame.zombie.SigninWebViewActivity`、`com.xizegame.zombie.PayWebViewActivity`
- **配置观察**：`AndroidManifest.xml` 中设置 `allowBackup=true`、`usesCleartextTraffic=true`（同时配置了 `networkSecurityConfig`），建议在安全合规评估中进一步核查 `networkSecurityConfig` 与 `DeepLinkActivity` 的意图处理逻辑。

## 4. 动画与过场资源存储架构定位

| 资源类别 | 技术/模块特征 | 存储与加载方式 |
| --- | --- | --- |
| 新手/Boss/飞龙 3D 动画 | `assets/c3x/*.c3b`（如 `novice_animation.c3b`、`dragon1_animation_newbie_fly.c3b`、`WsjBoss_animation_*.c3b`） | 明文内置在基础 APK 包内 |
| 角色常规立绘与骨骼动画 | Spine 2D（`spine` / `SkeletonAnimation`、`General/HeroSpine/%s.atlas` 等；未集成 Live2D），引导 CG（`XZGuidCGAnimtion.cpp`、`XZOpenCGAnimation.cpp`） | 经 `XXH32(8位大写) + MD5(32位大写)`（`0x273DEC8`）哈希命名与自定义编码打包在 `assets/0`–`F` 内，或随 `AssetsManager` 热更新下发 |
| 开屏与新手引导本地 `.mp4` | `XZVideo::init`（`0x22C0FD8`，`37wan.mp4`）与 `XZGuideVideo::init`（`0x24FEB3C`），调用 `VideoPlayer::setFileName`（`0x27F4CD4`，`videoSource=0`）-> `Cocos2dxVideoHelper` | 仅加载本地资源（支持远程流媒体的 `VideoPlayer::setURL` @ `0x27F4DF0` 全库零调用） |
| 好感度/约会/军械触发的专属“视频” | `XZHeroVideoListCell` / `XZCommonVideoListCell` / `XZArmsVideoListCell` -> `XZHeroVideoDownloadingView`（`0xB21F20`）+ `Cocos2dxDownloader` -> `XZHeroVideoPlayingView`（`0xB1DE6C`） | **远程按需下载的 Spine 骨骼动画资源组**（非 `.mp4`；索引自 `extra_res3.json`，从 `https://cdn.kowfan.xyz/images/extra_res/Android/` 下载至 `<writablePath>/extra_res2/` 并校验 `size` + 32 位小写 MD5 后通过 Spine `SkeletonAnimation` 渲染，详见 [02-remote-res-protocol.md](./02-remote-res-protocol.md)） |
