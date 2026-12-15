# 客户端原生解锁与资源注入分析

- **目标样本**：`com.hotgames.ik`（`v3.3.39` / `versionCode: 30339`）
- **核心模块**：`lib/arm64-v8a/libMyGame.so`（`XZCommonVideoListCell`）
- **技术目标**：在不依赖服务端下发解锁状态的前提下，通过客户端二进制补丁结合本地预置 `extra_res2` 资源容器，在原生引擎中直接渲染与播放未解锁的回忆/CG 动画（保留完整原生视口适配与事件音频）。

## 1. 实现原理概述

客户端对回忆列表项的访问控制完全集中在本地 UI 渲染与点击事件分发层，且播放所需资源由 CDN 静态托管（无服务端鉴权密钥下发）。通过以下两项客户端侧修改即可实现完整原生播放：

1. **二进制指令补丁**：修改 `XZCommonVideoListCell` 在列表渲染与触摸结束回调中的两处条件跳转指令，旁路未解锁状态下的灰锁遮罩与条件不满足提示弹窗；
2. **本地加密资源预置**：将全量 `extra_res` 资源以原始 `zbobv1` 容器格式按 `<X>/<XXH8><MD5_32>` 混淆路径写入应用私有目录 `/data/data/com.hotgames.ik/files/extra_res2/`，使 `ExtraRes::verifyGroupIntegrity`（`0xAD72A0`）完整性校验直接命中本地缓存并进入 `XZHeroVideoPlayingView` 播放。

## 2. 逆向定位与补丁点分析（`libMyGame.so`）

通过触摸事件调用链追踪确认，**「视频总览」**面板实际实例化的列表项类为 `XZCommonVideoListCell`（当单个英雄尚未获取时，英雄详情页下的「回忆」选项卡本身处于不可打开状态；而「视频总览」统一汇总展示了全部条目，且不受英雄获取状态前置阻断）：

```text
Java_org_cocos2dx_lib_Cocos2dxRenderer_nativeTouchesEnd
  └─> XZCommonVideoListCell::onTouchEnded (0x103DE3C)
        └─> 未解锁拦截分支 (0x103DF1C -> 0x103DF20 -> unk_103EA6C -> 提示弹窗 0x1D29120)
```

### 2.1 状态与外观控制逻辑

列表项刷新时，函数遍历 `[cell + 0x338 .. 0x340]` 中的已解锁条目字符串集合并与当前条目 ID（`[cell + 0x3E0 / 0x3E8]`）比对：

- **命中已解锁记录（`0x103CCC0` 分支）**：置标志位 `[cell + 0x410] = 1`，显示偏移 `0x4E8` 节点（彩色缩略图与播放图标），隐藏 `0x4F0` 与 `0x450` 锁态遮罩节点；
- **未命中记录（`0x103CE88` 分支）**：隐藏 `0x458` / `0x470` / `0x488` 节点，渲染灰度缩略图与锁定图标。

在触摸回调 `XZCommonVideoListCell::onTouchEnded`（`0x103DE3C`）中，代码在 `0x103DE98` 处读取 `[cell + 0x410]` 解锁标志位：若为 `0`（`CBZ W8, loc_103DF1C`），则跳转至“需要英雄达到指定星级”的 Toast 提示分支并终止播放流程；若非 `0`，则继续执行本地资源完整性校验与播放器初始化。

### 2.2 ARM64 指令补丁表

| 文件偏移 / 虚拟地址 | 原始指令（机器码） | 原始语义 | 补丁指令（机器码） | 补丁后效果 |
| --- | --- | --- | --- | --- |
| `0x103CC20` | `B.LS loc_103CE88`（`49 13 00 54`） | 未匹配到解锁记录时跳转至灰度锁定外观分支 | `B 0x103CCC0`（`28 00 00 14`） | 强制跳转至已解锁外观分支（点亮彩色缩略图并置位 `+0x410`） |
| `0x103DE98` | `CBZ W8, loc_103DF1C`（`28 04 00 34`） | `[cell + 0x410] == 0` 时拦截点击并弹出解锁条件提示 | `NOP`（`1F 20 03 D5`） | 消除拦截跳转，始终进入资源完整性校验与播放链路 |

> 注：`libMyGame.so` 中另存在单英雄维度的 `XZHeroVideoListCell`（`0xAD5C44`，含条件跳转 `0xAD6068` 与 `0xAD610C`，早期动态 Hook 脚本 [explorations/frida/unlock_cg.js](../explorations/frida/unlock_cg.js) 曾针对该类测试）。由于未获取英雄时无法直接进入单英雄「回忆」选项卡，实际通过「视频总览」观看时仅命中 `XZCommonVideoListCell` 的两处补丁（[tools/patch_apk.py](../tools/patch_apk.py) 同时包含四处偏移修改，互不影响）。

## 3. 复现步骤

### 3.1 生成客户端补丁包并重签名

使用纯标准库脚本 [tools/patch_apk.py](../tools/patch_apk.py) 对原包内 `lib/arm64-v8a/libMyGame.so` 打字节补丁并剥离旧 v1 签名块，随后对齐重签名并安装：

```bash
python3 tools/patch_apk.py path/to/com.hotgames.ik_3.3.39.apk /tmp/patched.apk

# 推荐 uber-apk-signer（自动完成 4KB zipalign 与重签名）
# 若改用 apksigner，因 libMyGame.so 为 STORED 未压缩格式，签名前须先执行 zipalign -p -f 4
java -jar uber-apk-signer.jar -a /tmp/patched.apk -o /tmp/signed

# 若设备已安装官方签名原包，首次需先执行 adb uninstall com.hotgames.ik
adb install -r /tmp/signed/patched-aligned-debugSigned.apk
```

首次安装完成后**先启动一次客户端完成初始化与线上热更**，确保 `/data/data/com.hotgames.ik/files/` 目录及最新配置就绪。

### 3.2 拉取原始加密容器并注入设备私有目录

通过 [tools/fetch_extra_res.py](../tools/fetch_extra_res.py) 的 `--raw-cache-dir` 模式从 CDN 拉取全量资源（内存解密校验通过后按 `extra_res2/<X>/<XXH8+MD5>` 保存原始 `zbobv1` 文件），打包推入设备并修正属主与 SELinux 上下文：

```bash
# 可选：若线上发布了新热更，可先拉取最新 extra_res3.json 刷新 data/inventory_live.csv（见 README）
python3 tools/fetch_extra_res.py \
  --inventory data/inventory_live.csv \
  --raw-cache-dir extra_res2 \
  --jobs 8

tar cf extra_res2.tar extra_res2
adb push extra_res2.tar /sdcard/
adb shell su -c 'cd /data/data/com.hotgames.ik/files && tar xf /sdcard/extra_res2.tar'
adb shell su -c 'chown -R $(stat -c %u /data/data/com.hotgames.ik):$(stat -c %g /data/data/com.hotgames.ik) /data/data/com.hotgames.ik/files/extra_res2 && restorecon -RF /data/data/com.hotgames.ik/files/extra_res2'
```

### 3.3 客户端内观看入口

启动客户端进入**「视频总览」**界面（注意：不要从尚未获取的单英雄详情页点「回忆」选项卡，未拥有该角色时该选项卡无法打开）。在「视频总览」中，全部条目均已点亮为解锁状态，点击任意条目即可免下载直接进入原生 Spine 播放器。

## 4. 注意事项与技术约束

- **容器格式约束**：写入 `/data/data/com.hotgames.ik/files/extra_res2/` 的文件必须保持 **`zbobv1` 原始编码格式**；客户端底层 `FileUtils` 读取时会自动执行解码，若直接放入明文文件会导致解码错误及 MD5 校验失败（触发 `ExtraRes::removeGroupLocalFiles` 自动清理）。
- **数据边界**：补丁仅作用于客户端本地视图渲染与播放入口，不发送任何异常业务报文，服务端账号状态仍保持原始未解锁记录。
- **签名与覆盖安装**：首次由官方签名包切换至重签名补丁包时需卸载原包；后续使用相同密钥重签名可通过 `adb install -r` 保留应用私有目录数据直接覆盖升级。
