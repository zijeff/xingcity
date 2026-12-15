# xingcity — 客户端远程 Spine 资源协议逆向与原生解锁研究

针对 Android Cocos2d-x 3.x 客户端（`com.hotgames.ik`，`v3.3.39` / `versionCode: 30339`）中“ CG 资源”的完整逆向分析、加密容器解码与客户端原生解锁复现工程。

> **免责声明**：本仓库仅包含安全研究文档、协议编解码算法与自动化分析脚本，**不包含**任何商业游戏安装包（APK）、原生二进制库、游戏贴图素材或渲染音视频文件。复现实验请自行准备对应版本样本并在合法授权范围内用于学习研究。

---

## 技术演进脉络

1. **静态分析与协议逆向**（[01-apk-overview.md](docs/01-apk-overview.md)、[02-remote-res-protocol.md](docs/02-remote-res-protocol.md)）
   - 澄清客户端内名为 `XZHeroVideo*` / `XZCommonVideoListCell` 的“远程视频”并非 `.mp4` 流媒体，而是按需从 CDN 拉取的 **Spine 2D 骨骼动画资源组**（`.json` + `.atlas` + `.png`）。
   - 还原 `AssetHash::toObfuscatedHashPath`（`0x273DEC8`）的 42 位混淆路径规则：`<XXH8[0]>/<XXH8><MD5_32>`（`XXH32(seed=0)` 大写 8 位 + `MD5` 大写 32 位）。
   - 还原 `zbobv1` 资源容器算法：去 6 字节尾标后按 8 字节循环密钥逐字节异或并循环右移 `(i % 8) + 1` 位。

2. **离线清单枚举与并发拉取**（[03-extra-res-enumeration.md](docs/03-extra-res-enumeration.md)）
   - 解码内置与线上热更版 `extra_res3.json` 清单，枚举全部 **265 个资源组（941 个子文件，约 473 MB）**，支持免登录并发下载及明文大小 + MD5 双重校验。

3. **早期技术探索：本地离线 WebGL 渲染及局限**（[05-offline-spine-render-exploration.md](docs/05-offline-spine-render-exploration.md)）
   - 早期尝试将拉取的 Spine 素材通过 `spine-webgl 3.7` + 无头 Chromium 批量离线渲染为 MP4（并修复孤儿图集区域名、引入 `ItemSpec` 相机参数）。
   - **发现固有局限**：① **画面比例失真**（离线固定设计分辨率假设与客户端动态 UI 视口裁剪不一致）；② **音效与配音完全缺失**（远程 `extra_res` 仅含骨骼贴图，语音与音效由客户端引擎在运行时按事件触发本地音频）。因此放弃离线导出路线。

4. **最终采纳方案：真机客户端原生解锁播放**（[04-in-game-native-unlock.md](docs/04-in-game-native-unlock.md)）
   - 对 `lib/arm64-v8a/libMyGame.so` 中的 `XZCommonVideoListCell` 打两处 ARM64 指令补丁（解除未解锁条目的灰锁外观与点击拦截弹窗）。
   - 将全量原始 `zbobv1` 容器资源按混淆路径写入 `/data/data/com.hotgames.ik/files/extra_res2/`，直接通过客户端原生完整性校验，在游戏原生引擎内实现**准确比例 + 完整配音音效**播放。

---

## 目录结构

```text
.
├── docs/                                      # 按研究演进顺序编号的技术报告
│   ├── 01-apk-overview.md                     # 基础包静态摸底与动画资源架构定位
│   ├── 02-remote-res-protocol.md              # 混淆路径、URL 拼接与下载校验链路逆向
│   ├── 03-extra-res-enumeration.md            # zbobv1 解密、清单枚举与批量拉取验证
│   ├── 04-in-game-native-unlock.md            # 【最终方案】客户端字节补丁 + 原生解锁播放
│   └── 05-offline-spine-render-exploration.md # 【早期探索】离线 WebGL 渲染管线与局限分析
├── tools/                                     # 主线工具链（纯 Python 3 标准库，零第三方依赖）
│   ├── hashpath.py                            # XXH32 + MD5 混淆路径计算
│   ├── zbob.py                                # zbobv1 资源容器加解密
│   ├── extra_res_inventory.py                 # 从解密后的 extra_res3.json 生成 CSV 清单
│   ├── fetch_extra_res.py                     # 并发拉取与校验（支持真机原始密文缓存 / 解密明文目录）
│   ├── build_audit_index.py                   # 生成已解密 Spine 素材的静态 HTML 审计索引
│   └── patch_apk.py                           # libMyGame.so 字节级解锁补丁工具
├── data/                                      # 预提取的轻量资源清单（不含游戏素材本体）
│   ├── inventory_live.csv                     # 线上热更版 265 组（941 文件）清单
│   ├── groups_live.csv                        # 线上版分组统计
│   ├── inventory_apk.csv                      # APK 内置版（253 组）对照清单
│   └── groups_apk.csv                         # APK 内置版分组统计
└── explorations/                              # 早期技术探索归档
    ├── spine-render/                          # 探索一：无头 Chromium + spine-webgl 3.7 离线渲染
    └── frida/                                 # 探索二：早期 Frida 动态 Hook 脚本与环境说明
```

---

## 快速复现指南（最终方案：真机客户端原生解锁）

主线工具仅使用 **Python 3 标准库**，无需创建虚拟环境或安装 `pip` 依赖；真机需具备 Root 权限并配置好 `adb` 与 APK 签名工具（如 `uber-apk-signer` 或 `apksigner`）。

### 1. 生成客户端解锁补丁包并安装

准备原版 APK（`com.hotgames.ik` `v3.3.39`，`versionCode: 30339`，SHA-256 见 [01-apk-overview.md](docs/01-apk-overview.md)）：

```bash
python3 tools/patch_apk.py path/to/com.hotgames.ik_3.3.39.apk /tmp/patched.apk

# uber-apk-signer 会自动完成 4KB zipalign 对齐与重签名（若用 apksigner 需先执行 zipalign -p -f 4）
java -jar uber-apk-signer.jar -a /tmp/patched.apk -o /tmp/signed

# 若设备已安装官方签名原包，首次需先执行 adb uninstall com.hotgames.ik
adb install -r /tmp/signed/patched-aligned-debugSigned.apk
```

首次安装后建议**先启动一次游戏**完成目录初始化与线上热更，再执行下一步资源注入。

### 2. 拉取全量原始 `zbobv1` 资源并推入设备

使用 `data/inventory_live.csv` 并发拉取线上资源（内存解密校验大小与 MD5 后，按游戏原生混淆路径落盘原始 `zbobv1` 文件至 `extra_res2/`；若游戏发布了新热更，可先执行下方的清单刷新命令更新 CSV）：

```bash
python3 tools/fetch_extra_res.py \
  --inventory data/inventory_live.csv \
  --raw-cache-dir extra_res2 \
  --jobs 8

tar cf extra_res2.tar extra_res2
adb push extra_res2.tar /sdcard/
adb shell su -c 'cd /data/data/com.hotgames.ik/files && tar xf /sdcard/extra_res2.tar'
adb shell su -c 'chown -R $(stat -c %u /data/data/com.hotgames.ik):$(stat -c %g /data/data/com.hotgames.ik) /data/data/com.hotgames.ik/files/extra_res2 && restorecon -RF /data/data/com.hotgames.ik/files/extra_res2'
```

### 3. 游戏内观看入口

启动游戏进入「视频总览」面板查看（注：当具体英雄尚未获取时，单英雄详情页下的「回忆」选项卡无法打开；「视频总览」由 `XZCommonVideoListCell` 承载，所有原先锁定的条目在此均已点亮，点击即可免下载直接原生播放，保留完整音效与原比例适配）。

---

## 常用单点工具命令

```bash
# 1) 计算任意相对路径的 42 位混淆缓存路径
python3 tools/hashpath.py "extra_res3.json"
# -> 4/4779F050624DD6880FA2AFA17382FDC25B2198BC

# 2) 解密或加密单个 zbobv1 容器文件
python3 tools/zbob.py input.bin decrypted.json
python3 tools/zbob.py --encrypt decrypted.json re_encrypted.bin

# 3) 拉取线上最新热更版 extra_res3.json 并重新生成清单
curl -fsSL "https://cdn.kowfan.xyz/images/download_res/Android/4/4779F050624DD6880FA2AFA17382FDC25B2198BC" -o /tmp/extra_res3.bin
python3 tools/zbob.py /tmp/extra_res3.bin /tmp/extra_res3.json
python3 tools/extra_res_inventory.py /tmp/extra_res3.json data live

# 4) 拉取解密明文素材并生成静态贴图/骨骼审计页
python3 tools/fetch_extra_res.py --inventory data/inventory_live.csv --dest remote/extra_res/live --jobs 8
python3 tools/build_audit_index.py remote/extra_res/live
```
