# BGI / Ethornell → Ren'Py & Android APK 移植工具链与实战指南

> 一套将 **BGI / Ethornell 引擎**视觉小说自动化反编译为精简 **ADV JSON IR**，并构建为 **PC / Android 双端可玩 Ren'Py 工程（含多层表情合成、独立音轨、移动端触控适配与 WebDAV 云存档同步）** 的完整开源工具链。

---

## 一、方案选型：为什么走「BGI → JSON IR → Ren'Py」？

与 NScripter（ONScripter）或 Kirikiri2（Kirikiroid2）不同，**BGI / Ethornell 在 Android 端缺乏成熟且兼容商业自定义脚本（`._bp` / `._bs`）的通用模拟器**。我们对比了几种移植路线：

| 方案 | Galgame 刚需系统（存档/回退/历史/快进/自动/音量） | Android 打包 | 开发周期与维护成本 |
| :--- | :--- | :--- | :--- |
| **Ren'Py（推荐主力）** | 原生开箱即用，自带全部核心功能 | 官方 RAPT 一键打 Release APK | 低（专注反编译与资产管线） |
| **HTML5 + Capacitor** | 需手写状态机与存档 UI | WebView 打包或浏览器离线试玩 | 中（适合轻量逻辑原型） |
| **Godot / 原生 Kotlin** | 需从零实现全部 ADV UI 与音画通道 | 需独立维护 Android 构建与触摸逻辑 | 高 |

### 为什么选「Ren'Py + WebDAV」做 PC ↔ Android 存档同步？
- Ren'Py 的存档（`*.save` 与 `persistent`）**PC 与 Android 格式完全互通**。
- Android 11+ 对 `Android/data/<包名>/files` 存在系统级访问限制，传统第三方网盘同步（如 Syncthing）需要用户手动授权或导出。
- Ren'Py 内置完整 Python 标准库（`urllib` + `zipfile` + `base64`），可直接在游戏内实现 **WebDAV（如坚果云）一键压缩上传 / 下载覆盖**，彻底绕开沙盒目录限制。

---

## 二、整体架构与技术流水线

```text
BGI 封包 (*.arc)
  ├─ [1] 解包与解压: BURIKO ARC20 + DSC FORMAT 1.00 (LCG + Canonical Huffman + LZ77)
  │                 └─ 特殊 Huffman 边界脚本使用 GARbro.Console.exe 兜底
  ├─ [2] 脚本反编译: BurikoCompiledScriptVer1.00 栈式 VM 解析 -> 精简 ADV JSON IR
  ├─ [3] 动画表解析: data06* (BurikoAnimationDefinition / DefinitionSet) -> 表情差分图层映射
  ├─ [4] 资产转换管线:
  │      ├─ 图像: Image.Convert.exe (40文件批处理并发) -> Pillow 缩放裁帧 -> WebP
  │      ├─ 音频: 剥离 BGI `bw  ` 64 字节头 -> 无损标准 .ogg (BGM / SE / Voice / BGV)
  │      └─ 视频: FFmpeg 转码 720p VP8/Vorbis .webm
  └─ [5] Ren'Py 工程生成 & Android RAPT 打包:
         ├─ Composite((w, h), ...) 多层立绘合成 + 5 档精确 X 坐标站位
         ├─ 路由串接 + 简体中文 UI + 触控快捷栏 + WebDAV 云存档 + 手机返回键退出确认
         └─ renpy.exe lint 校验 -> RAPT Gradle Release APK
```

### 核心技术细节

1. **BGI 脚本虚拟机字节码结构（`BurikoCompiledScriptVer1.00`）**
   - 文件头：`BurikoCompiledScriptVer1.00\0`（28 字节）+ `extra_size`（代码起始偏移 `28 + extra_size`），含导入表与导出函数表，后接 32-bit 字对齐指令流与 CP932 字符串池。
   - 关键指令：`0x00 PUSH_INT`、`0x01 PUSH_OFF`、`0x03 PUSH_STR`、`0x3F SYSCALL(argc, id)`（`0xFE` 行号、`0xFB` 语句标签、`0xE0/0xE1` work 变量读写、`0xE5/0xE6` 全局标志、`0x107` 系统查询）、`0x1C CALL_EXT`（`_DrawScene`、`_DrawBS`、`_FadeBS`、`_PlayBGM`、`_PlayVoice`、`_SelectEx` 等）、`0x140 SAY`（5 参）、`0x19 JCOND`、`0x18 JMP_18`、`0xF6 CALL_SCR`（双栈弹出：脚本名 + 参数）。

2. **精简 ADV JSON IR 规范**
   - **MVP 核心 6 指令**：`bg`、`show`、`say`、`bgm`、`choice`、`if`（可直接驱动 Python CLI / HTML5 原型或最小 Ren'Py 脚本）。
   - **完整版扩展指令**：`se`、`ambient`（流式环境音）、`bgv`（循环背景语音）、`clear_bs`、`fx`（震屏等）、`wait`、`sns`（手机聊天气泡）、`set_var`、`call_script`。

3. **多层立绘合成与体积控制**
   - 解析 `BurikoAnimationDefinition`（识别 3 帧眨眼竖向拼接图并只裁取首帧）与 `BurikoAnimationDefinitionSet`（组合预设还原底图 + 脸红 + 眼 + 眉 + 嘴 + 汗滴等差分图层）。
   - 全量图像通过 `Image.Convert.exe` 批量 40 文件并发解码（比单次拉起进程提速约 **20 倍**），背景适配为 `1280x720 WebP`，立绘身体与差分统一 `0.5x` 缩放并利用 Ren'Py `Composite((w, h), (0, 0), ...)` 精确叠图；整包控制在 **1.1 GB 左右**（远低于 Android APK 2GB 限制）。

---

## 三、实机踩坑与关键修复清单（已验证）

本仓库已将实战中踩过的 9 个关键坑全部固化到代码与模板中：

1. **`_DrawBS` 坐标偏移差一位**：BGI `_DrawBS` 参数中 `args[idx + 7]` 才是横向坐标 `X`（`0x10000000` 表示保持居中 `0`），`args[idx + 8]` 是纵坐标 `Y`。错读会导致多人同屏立绘完全重叠。
2. **Android 端系统设置报错（`gui/phone/` 缺失）**：仅在 PC 运行 `guisupport.rpy` 不会生成 `gui/phone/` 目录，打包后必须同步将 `button`、`bar`、`slider`、`scrollbar` 复制到 `game/gui/phone/`。
3. **`QuickSave()` 不接受 `confirm` 参数**：Ren'Py 8 中 `QuickSave()` 本身即无确认保存，传入 `confirm=False` 会在加载快捷栏时直接抛出 `TypeError` 闪退；只有 `QuickLoad(confirm=False)` 支持该参数。
4. **触屏端快捷栏被 `variant "touch"` 覆盖**：`screens.rpy` 底部存在独立的 `screen quick_menu(): variant "touch"`，只修改 PC 版 `quick_menu` 不会在手机生效，必须同步更新 `variant "touch"`。
5. **Android 主菜单与返回手势退出**：默认 `screens.rpy` 用 `if renpy.variant("pc"):` 隐藏了手机端退出按钮。需移除该限制并设 `Quit(confirm=True)`，同时在 `main_menu` 绑定 `K_AC_BACK -> Quit(confirm=True)`、在 `say` 绑定 `K_AC_BACK -> ShowMenu()`、在各子菜单绑定 `K_AC_BACK -> Return()`；并删除「关于」按钮防止小屏按钮重叠。
6. **`gui.scale()` 缺失**：复用 SDK `gui/game/` 模板时，须单独保留 `gui_scale.rpy` 提供 `init -100 python in gui: def scale(n): return int(n)`，并在首次生成 GUI 图片后删除 `guisupport.rpy`，防止每次启动重置样式。
7. **Android 文件名大小写敏感**：所有导出的 `.webp`、`.ogg` 必须全小写落盘，脚本生成器按小写索引磁盘实际文件名进行引用。
8. **Ren'Py 空 `if` 块报错**：当原脚本某个 `if` 分支仅包含被注释的指令时，必须在块末尾自动补 `pass`。
9. **BGI 注音与主角默认名**：将 BGI `<R读音>汉字</R>` 转换为 Ren'Py `{rb}汉字{/rb}{rt}读音{/rt}`，并将占位发言人名称映射为主角默认名；同时提供「文本框透明度」滑块、紧凑文本框高度与「上一选项」快捷回档。

---

## 四、环境要求与快速使用

### 依赖环境
- **Python 3.10+** + `Pillow`（需开启 WebP 支持）
- **GARbro-Mod**（含 `GARbro.Console.exe` 与 `Image.Convert.exe`）
- **Ren'Py SDK 8.x**（已配置 RAPT 与 Android SDK）
- **JDK 21 / 25 (x64)**（已配置 `JAVA_HOME`）
- **FFmpeg**（用于 OP 视频转码 `.webm`）

### 标准执行顺序
```powershell
# 1. 解包并解压脚本封包
python tools/bgi_unpack.py unpack --raw-dir "<WORK_DIR>/raw_arc" --out-dir "<WORK_DIR>/unpacked"

# 2. 解析动画/表情组合表 (data06*)
python tools/bgi_anim_table.py --input-dir "<WORK_DIR>/decompressed/data06000" --out "<WORK_DIR>/ir_output/anim_tables.json"

# 3. 批量提取并压缩真实图像 (WebP) 与音频 (OGG)
python tools/extract_assets.py --game-dir "<GAME_DIR>" --work-dir "<WORK_DIR>" --image-convert "<GARBRO_DIR>/Image.Convert.exe"

# 4. 构建完整多线 Ren'Py 工程
python tools/build_full_renpy.py --work-dir "<WORK_DIR>" --game-title "游戏名称" --default-mc-name "主角默认名"

# 5. 校验与编译 Android APK
& "<RENPY_SDK_DIR>/renpy.exe" "<WORK_DIR>/renpy_prototype" lint
& "<RENPY_SDK_DIR>/renpy.exe" "<RENPY_SDK_DIR>/launcher" android_build "<WORK_DIR>/renpy_prototype" --destination "<WORK_DIR>/apk_dist"
```

---

## 五、后续更新与 GitHub 同步（含敏感信息检查）

每次修改本仓库代码或文档后，直接运行仓库根目录的同步脚本（推送前会自动执行 `tools/audit_sensitive.py` 检查，若发现本地路径、密钥、游戏原文或账号密码会自动拦截）：

```powershell
.\sync_github.ps1 "描述本次更新内容"
```
