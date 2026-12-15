# `extra_res` 远程资源容器解码、清单枚举与批量拉取

- **目标模块**：`extra_res3.json` 资源索引与 `zbobv1` 加密容器
- **分析目标**：还原资源容器编码算法，离线枚举远程 Spine 资源组完整清单，并在无需登录态的前提下实现带完整性校验的批量拉取

## 1. 核心结论

1. **索引内置于 APK 且支持离线枚举**：`extra_res3.json` 以混淆路径 `assets/4/4779F050624DD6880FA2AFA17382FDC25B2198BC` 打包在基础包中，解码后即为完整的远程资源组清单。
2. **线上热更索引优先级高于内置索引**：该清单同时托管于热更 CDN（`download_res/Android/4/4779F0...`）；对比基础包内置版本，线上热更版资源组数量由 253 组扩展至 265 组。
3. **全量资源采用哈希路径与自定义容器封装**：清单内全部 941 个子文件的混淆标志均为开启状态（`ob == true`），远程 URL 均通过 `XXH32 + MD5` 混淆路径寻址；远端落盘文件为 `zbobv1` 容器格式，体积比明文固定多出 6 字节尾标。

## 2. `zbobv1` 容器格式与解码算法

包内哈希资源与远端 `.json` / `.atlas` / `.png` 文件均采用 `zbobv1` 容器封装：

```text
容器结构: <ciphertext_payload> + b"zbobv1" (6 bytes)
解码变换: plaintext[i]  = ror8(ciphertext[i] ^ KEY[i % 8], (i % 8) + 1)
编码变换: ciphertext[i] = rol8(plaintext[i],  (i % 8) + 1) ^ KEY[i % 8]
8字节密钥: KEY = 78 21 7A 40 6F 23 62 24
```

加解密工具实现见 [tools/zbob.py](../tools/zbob.py)：

```bash
python3 tools/zbob.py <input.bin> <output.dec>
python3 tools/zbob.py --encrypt <input.dec> <output.bin>
```

容器解码交叉校验结果：

| 校验样本 | 解码验证结果 |
| --- | --- |
| `assets/4/4779F0...` | 成功解析为合法 JSON，包含 253 个资源组定义 |
| 线上 `general_71_memory1.json` | 解码后明文 MD5 为 `2948b63519b1d2d1dbf516b445cd2b5f`，与 `extra_res3.json` 中记录的 `hash` 字段完全一致 |
| 线上 `general_71_memory1.atlas` | 解码后为标准 Spine Atlas 文本描述 |

## 3. 清单枚举与版本差异对比

使用 [tools/extra_res_inventory.py](../tools/extra_res_inventory.py) 对基础包内置清单与线上热更清单分别解析，统计如下：

| 指标 | APK 内置索引（`30339.1.0`） | 线上热更索引（`30340.35.1`） |
| --- | --- | --- |
| 资源组总数 | 253 | **265** |
| 子文件总数 | 905 | **941** |
| 明文总字节数 | 457.1 MB | **473.2 MB** |
| 类别分布（Hero / Dragon / Soldier / Activity） | 210 / 20 / 20 / 3 | 222 / 20 / 20 / 3 |
| 文件类型分布（json / atlas / png） | 251 / 253 / 401 | 263 / 265 / 413 |

线上热更版相对 APK 内置版的主要差异：

- **新增 12 个 Hero 资源组**：`general_111/112/114/115/116/118` 的 `memory1` 与 `memory2`。
- **资源内容替换**：`general_113_memory2` 在 APK 内置清单中为残缺占位文件（atlas `195 B`，`-0.png` `1,625 B`），线上版本已替换为完整立绘资源（atlas `3,319 B`，`-0.png` `709,772 B`）。
- **缺失骨骼定义的组**：`general_115_memory2` 与 `general_26_memory3` 两组仅包含 `.atlas` 与贴图，不含 `.json` 骨骼文件。

生成的结构化清单数据：

- [data/inventory_live.csv](../data/inventory_live.csv)：线上版 941 条文件级记录（含 `group`、`rel_path`、`size`、`md5`、`remote_url`、`cache_path`）
- [data/groups_live.csv](../data/groups_live.csv)：线上版 265 条资源组汇总
- [data/inventory_apk.csv](../data/inventory_apk.csv) / [data/groups_apk.csv](../data/groups_apk.csv)：APK 内置版对照数据

## 4. 远程 URL 构造与校验值语义区分

```text
URL    = https://cdn.kowfan.xyz/images/extra_res/Android/ + <XXH8[0]>/<XXH8><MD5_32>
XXH8   = XXH32(rel_path, seed=0) 的大写 8 位十六进制
MD5_32 = MD5(rel_path) 的大写 32 位十六进制
```

客户端两套资源清单的哈希语义存在关键差异，逆向与校验时不可混用：

- **`extra_res3.json`**：`size` 与 `hash` 字段记录的是**解码后明文**的字节数与 MD5；远端实际传输的 `zbobv1` 容器满足 `Content-Length == size + 6`。（注：客户端 `FileUtils::getDataFromFile` 在底层读取时会自动剥离并解密 `zbobv1` 容器，因此 `ExtraRes::verifyGroupIntegrity` 在内存中校验的也是明文大小与 MD5，而落盘在 `extra_res2/` 中的文件必须保持 `zbobv1` 加密容器格式。）
- **`proj.manifest`（热更新清单）**：`md5` 字段记录的是**原始 `zbobv1` 容器文件**的落盘 MD5。

## 5. 单点连通性与匿名访问验证

| 测试对象 | 响应与校验结果 |
| --- | --- |
| `general_71_memory1.json`（内置与线上共有） | `HTTP 200`，响应长度 `626,373 B = 626,367 + 6`，解码后 MD5 与索引一致 |
| `general_111_memory1.{json,png,atlas}`（线上新增组） | 3 个文件均返回 `HTTP 200`，字节数均精确等于 `size + 6` |

验证表明：**CDN 资源节点未校验会话凭证或设备签名，凭混淆路径即可直接匿名拉取全部静态资源。**

## 6. 批量拉取与完整性验证

并发拉取工具 [tools/fetch_extra_res.py](../tools/fetch_extra_res.py) 支持多线程下载、指数退避重试、幂等断点跳过，并在内存中实时执行 `zbobv1` 解密以及明文 `size` + `MD5` 双重校验。

### 6.1 增量资源组抽样验证

针对线上新增的 12 个 Hero 资源组执行过滤拉取：

```bash
python3 tools/fetch_extra_res.py \
  --inventory data/inventory_live.csv \
  --dest remote/extra_res/live \
  --filter 'general_(111|112|114|115|116|118)_memory' --jobs 8
```

| 指标 | 结果 |
| --- | --- |
| 子文件数量 | 35（png 12 / json 11 / atlas 12） |
| 明文总体积 | 14.80 MB |
| 校验失败数 | 0（PNG 魔数、Spine JSON 结构与 Atlas 头全部合法） |

### 6.2 全量资源拉取与校验统计

```bash
# 拉取并输出解密明文（用于离线结构审计）
python3 tools/fetch_extra_res.py \
  --inventory data/inventory_live.csv \
  --dest remote/extra_res/live --jobs 8

# 生成静态 HTML 资源审计索引页
python3 tools/build_audit_index.py remote/extra_res/live
```

| 指标 | 结果 |
| --- | --- |
| 成功率 | 941 / 941 成功，0 失败 |
| 明文总体积 | 473.21 MB |
| 完整性校验 | 941 个文件全部通过明文 `size` 与 32 位 MD5 双重比对 |
| 格式合法性抽检 | 413 个 PNG 文件头魔数全部正确；263 个 Spine JSON 全部通过语法解析 |

若用于客户端本地注入（见 [04-in-game-native-unlock.md](./04-in-game-native-unlock.md)），可通过 `--raw-cache-dir extra_res2` 参数在完成上述内存完整性校验后，直接按 `<cache_path>` 目录层级保存原始 `zbobv1` 容器文件。

## 7. 边界说明与关联文档

- `extra_res3.json` 仅索引 `MemorySpine` 类扩展动画资源（角色、飞龙、士兵及活动回忆剧情）；常规热更新资源（`download_res/Android/`）与玩家头像资源（`slg_avatar/`）由各自独立的模块管理。
- 关联分析：
  - 客户端原生解锁播放方案：[04-in-game-native-unlock.md](./04-in-game-native-unlock.md)
  - 早期本地离线 WebGL 渲染探索与局限分析：[05-offline-spine-render-exploration.md](./05-offline-spine-render-exploration.md)
