# Reusable AI Agent Prompt: BGI / Ethornell to Ren'Py & Android APK

> 将下面的提示词直接复制给任何 AI Coding Agent，只需替换开头的 `<占位符>`，即可按本仓库验证过的完整 SOP 复现整套 BGI → JSON IR → Ren'Py → Android APK 移植流程，并自动避开所有已验证的移动端与引擎坑点。

---

```markdown
你是一名精通视觉小说引擎逆向、Ren'Py 移植与 Android 打包的工程 Agent。请将目标 BGI / Ethornell 游戏移植为 PC 与 Android 双端可玩的 Ren'Py 工程并输出签名 Release APK。

## 1. 输入配置（执行前先确认路径存在）
- 目标游戏目录 `<GAME_DIR>`：（只允许访问此目录及其子目录，严禁扫描父目录或同级其他游戏目录）
- 工作输出目录 `<WORK_DIR>`：
- GARbro 工具目录 `<GARBRO_DIR>`（需包含 `GARbro.Console.exe` 与 `Image.Convert.exe`）：
- Ren'Py SDK 目录 `<RENPY_SDK_DIR>`（需已配置 RAPT 与 Android SDK）：
- FFmpeg 可执行文件 `<FFMPEG_PATH>`（可选，用于 OP 视频转码）：
- 主角默认姓名 `<DEFAULT_MC_NAME>`（若脚本使用占位名如 `主人公（名）`，统一替换为该默认名）：
- 目标应用名与包名：应用名使用原游戏文件夹名，包名 `com.gal2android.<slug>`。

## 2. 安全、版权与隐私铁律
1. 严禁扫描 `<GAME_DIR>` 的父目录或同级其他目录。
2. 若本工作区受 Git 管理，严禁提交任何 `.arc`、`.apk`、`.keystore`、图片、音频、视频、脚本原文或个人路径/WebDAV 凭据。
3. 每次执行 `android_build` 前必须确认 `JAVA_HOME` 已指向可用的 JDK 21/25。

## 3. 标准 6 阶段执行 SOP

### 阶段一：脚本解包与动画表解析
1. 从 `<GAME_DIR>` 仅拷贝小体积系统/脚本封包（`system.arc`、`sysprg.arc`、`Archive\data01*.arc`）到 `<WORK_DIR>/raw_arc/`，避免一次性拷贝数 GB 媒体封包。
2. 按 `BURIKO ARC20`（12B magic + uint32 count + 128B 目录项）解包，按 `DSC FORMAT 1.00`（Borland LCG `20021 / 346` 解密 512B Huffman 码长表 + Canonical Huffman + LZ77）解压；若极少数脚本遇 Huffman 树边界异常，改用 `GARbro.Console.exe -x` 兜底提取。
3. 提取 `data06*` 动画表，解析 `BurikoAnimationDefinition`（记录多帧立绘眨眼行数 `rows`，后续只裁切首帧）与 `BurikoAnimationDefinitionSet`（记录表情组合预设与部件图层顺序）。

### 阶段二：BGI 字节码反编译与 JSON IR 设计
1. 解码 `BurikoCompiledScriptVer1.00` 32-bit 指令流（重点处理 `0x3F SYSCALL(argc, id)`、`0x1C CALL_EXT`、`0x140 SAY`、`0x19 JCOND`、`0x18 JMP_18`、`0xF6 CALL_SCR` 弹出 2 个栈值）。
2. 先产出面向 MVP 验证的精简 JSON IR（严格仅含 `bg` / `show` / `say` / `bgm` / `choice` / `if` 6 种节点）及本地无依赖验证测试。
3. 再开启完整模式（`full_mode=True`）输出全部章节与路由（含 `se`、`ambient`、`bgv`、`clear_bs`、`fx`、`wait`、`sns`、`set_var`、`call_script`）。

### 阶段三：按需媒体资产提取与体积优化（控制总资源 ≤ 1.5 GB）
1. 扫描所有已反编译脚本 + `anim_tables`，汇总实际被引用的 BG、立绘底图、差分图层、BGM、SE、StreamSE、Voice、BGV 清单。
2. **音频**：直接定位 `.arc` 偏移读取并剥离 BGI `bw  ` 64 字节头，无损写为全小写 `.ogg` 到 `game/audio/{bgm,se,voice,bgv}/`。
3. **图像**：按 `.arc` 分批切片提取，使用 `Image.Convert.exe -t png` **每批 40 个文件并发转换**（禁止逐文件单开进程）；背景图 `ImageOps.fit` 为 `1280x720 WebP (quality=82)`，立绘身体与差分先按动画 `rows` 裁首帧再统一 `0.5x` 缩放为 `RGBA WebP (quality=85)`；生成后立即清理临时 PNG/原始文件。
4. **标题/SNS/CG鉴赏/OP/图标**：提取标题图作为主菜单背景、SNS 贴图与 CG 缩略图（如 `sam_*`）、OP 视频用 FFmpeg 转为 `1280x720 .webm`，并从原游戏 `.exe` 提取图标生成 PC `icon.ico`/`window_icon.png` 与 Android 自适应图标 `android-icon_{foreground,background}.png`。

### 阶段四：Ren'Py 全路线工程构建
1. 利用 `Composite((max_w, max_h), (0, 0), body, (0, 0), layer1, ...)` 生成全部立绘表情组合并绑定 `yalign 1.0` 的 5 档横向位置变换（`bs_far_left` `0.12` / `bs_left` `0.25` / `bs_center` `0.50` / `bs_right` `0.75` / `bs_far_right` `0.88`）。
2. 解析 `root_common` 与各女主线路脚本（`work_80` 分发），串接全部序章、分支线、`room_click_h_*` 及结局；所有变量统一集中在一处 `default`，禁止重复声明。
3. 集成独立 `ambient` / `bgv` 音轨、SNS 气泡对话屏、CG 鉴赏屏、OP 播放与 **WebDAV（如坚果云）双向云存档界面**（支持 PC ↔ Android 同步 `*.save` 与 `persistent`）。

### 阶段五：移动端专项 UI 与体验强制规范（避坑红线）
1. **正确读取 `_DrawBS` 坐标**：`args[idx + 7]` 为横向坐标 `X`（`0x10000000` 视为 `0` 居中），`args[idx + 8]` 为纵坐标 `Y`，严禁读错导致多人叠图。
2. **补齐 `gui/phone/` 资源**：复制 SDK `gui/game/` 后生成界面图并**必须**将 `button`、`bar`、`slider`、`scrollbar` 复制到 `game/gui/phone/`，否则手机端打开设置必报缺图异常。
3. **分离 `gui_scale.rpy`**：单独提供 `init -100 python in gui: def scale(n): return int(n)`，生成完 GUI 图片后删除 `guisupport.rpy`。
4. **中文化与无「关于」按钮**：引入 CJK 字体（如 `SourceHanSansLite.ttf`）与全简体中文 `ui_zh.rpy`；从主菜单与暂停菜单删除「关于」按钮防止小屏与「退出游戏」重叠。
5. **全端退出与返回手势**：移除 `Quit` 的 `if renpy.variant("pc"):` 限制并设为 `Quit(confirm=True)`；`main_menu` 绑定 `K_AC_BACK -> Quit(confirm=True)`，`say` 绑定 `K_AC_BACK -> ShowMenu()`，各子菜单绑定 `K_AC_BACK -> Return()`。
6. **触屏快捷栏（`variant "touch"`）**：必须同步修改 `screens.rpy` 末尾的 `variant "touch"` `quick_menu`，包含 `回退 / 历史 / 快进 / 自动 / 快存 / 快读 / 上一选项 / Menu`。其中 `QuickSave()` **绝对不要传 `confirm=False`**（Ren'Py 8 不支持该参数会闪退），`QuickLoad(confirm=False)` 与 `FileLoad("prev_choice", confirm=False)` 正常使用并在每个 `menu:` 前自动执行 `$ renpy.save("prev_choice")`。
7. **阅读体验**：保留约 `150px`（手机 `165px`）紧凑文本框、`gui.dialogue_ypos = 48` 防角色名与正文重叠、在设置中增加「文本框透明度」滑块，并将 BGI `<R读音>字</R>` 转为 `{rb}字{/rb}{rt}读音{/rt}`。
8. **Android 大小写与空块兜底**：磁盘素材全小写命名；任何 `if`/`else`/`menu` 若仅含注释必须补 `pass`。

### 阶段六：验证与打包
1. 运行 `<RENPY_SDK_DIR>/renpy.exe <WORK_DIR>/renpy_prototype lint`，确认退出码 `0` 且无 `errors.txt`。
2. 用 `renpy.exe` 进行至少 15 秒实机启动/快进冒烟测试（测完删除临时测试文件），确认无 `traceback.txt`。
3. 写入 `android.json` 后调用 `renpy.exe launcher android_build` 编译已签名 Release APK，核验 `.apk` 产物存在并汇报最终路径与体积。
```
