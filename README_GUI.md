# DouK-Downloader 简易窗口版（自用）

只给自己用的窗口壳：粘贴抖音账号主页链接 → 点“开始下载” → 批量下该账号的发布作品。
不改下载引擎，不做合集/评论/直播/TikTok。

## 怎么跑（Windows）

```bat
cd C:\路径\到\TikTokDownloader
pip install -r requirements.txt
python gui.py
```

要求 Python 3.12+。先跑通源码版，不用打包 exe。

## 打包成 Windows exe（不用装 Python，双击就能用）

上游打包用 cx_Freeze，本窗口版沿用同一套，只换入口：

- 打包脚本：`setup_gui.py`（入口 `gui.py` → `DouK-GUI.exe`，窗口模式 `Win32GUI`，不弹黑框）
- 自动构建：`.github/workflows/build-gui-exe.yml`（手动触发）

在 fork 的 GitHub 页面操作：Actions → “构建窗口版可执行文件” → Run workflow → 等它跑完 → 在该次运行页下载 `DouK-GUI_Windows_X64_日期` 压缩包/文件夹，解压后双击 `DouK-GUI.exe`。产物未签名，Windows SmartScreen 出现时点“更多信息 → 仍要运行”。

## Cookie 获取：两种方式

- **登录授权拿 Cookie（推荐）**：点「登录抖音，自动获取 Cookie」，会弹出本机 Edge，在里面扫码登录抖音，登录完点「我已登录，获取 Cookie」，Cookie 会自动填进输入框。登录态存在 exe 目录下的 `.edge-profile` 里，下次一般不用重新登录。源码版运行需要先装一个小库：`pip install websocket-client`（exe 版已内置）。
- **手动粘贴**：以前的老办法，从浏览器开发者工具里复制 Cookie 粘进来也行；留空则用已保存的配置。

## 界面怎么填

| 栏位 | 说明 |
|---|---|
| 账号主页链接 | `https://www.douyin.com/user/...`；短链 `https://v.douyin.com/...` 也能直接粘，由原项目联网解析 |
| Cookie（抖音） | 留空用已保存的配置；填了就保存并覆盖 `Volume/settings.json` 里的 `cookie` |
| 保存位置 | 默认程序目录；文件存到该目录下的 `Download` 文件夹（原项目 root + folder_name 的规则）；「打开下载目录」直接打开 `Download` 文件夹看已下载的视频 |

> 注意：第一版 exe 有个 bug，默认保存位置会指到 `...\lib\library.zip`（打包后 `__file__` 的路径），已修：exe 版现在默认就是 exe 所在目录。如果还看到 library.zip，说明跑的是旧版 exe，请用新版。
| 免责声明复选框 | 必须勾选，第一次勾选后会记住（`gui_state.json`），并写入原项目数据库的 Disclaimer 配置 |
| 开始下载 | 下载时按钮变灰，进度条和“已下载 x / 共 y 个”实时更新，日志框显示程序输出 |

## 它调用了原项目哪些东西

入口和调用链（均来自原项目源码，只读确认，未在本机执行）：

- `main.py`：`async with TikTokDownloader() as downloader: await downloader.run()`
- `src/application/TikTokDownloader.py`：`TikTokDownloader`（建 `Parameter`、读 `settings.json`、管 Cookie）
- `src/application/main_terminal.py`：`TikTok`
  - `TikTok.links.run(url, "user")`（`src/link/extractor.py` 的 `Extractor`）：短链先由 `Requester` 联网跟随跳转，再用正则从 `https://www.douyin.com/user/<sec_user_id>` 提取 sec_user_id
  - `TikTok.deal_account_detail(index=1, sec_user_id=..., tab="post")`：取账号信息 → 取发布作品列表 → 提取 → `Downloader.run()` 下载
- 配置：`src/config/settings.py` 的 `Settings`（`Volume/settings.json`），Cookie 由 `src/module/cookie.py` 的 `Cookie.run()` 校验并写入；保存目录由 `Parameter.__check_root`（空 = 项目根目录）+ `folder_name="Download"` 决定。

## 验证情况

- `python -m py_compile gui.py` 通过。
- `python gui.py --dry-run <链接>` 通过：只校验链接格式、本地提取 sec_user_id、打印将要调用的两个入口，不联网、不下载、不 import 上游代码。
- **真实下载未在本机实测**：本机收到的第三方代码执行风险提示，禁止在本机运行/导入上游代码。请在你自己的 Windows 上先跑一个作品少的账号试一次，确认能下、路径对，再批量用。
- 未验证点：
  - 短链解析：只从源码确认了 `Requester.run` 会联网跟随跳转，未实测。
  - 日志实时显示：依赖 rich console 写到 stdout，本 GUI 在 worker 线程里重定向了 stdout；若某行日志不经过 stdout（例如直接写日志文件），日志框里就看不到那行，但下载本身不受影响。
  - 首次运行：`Volume/settings.json` 和 `DouK-Downloader.db` 由原项目首次启动时自动生成；`Disclaimer` 由 GUI 在勾选后写入数据库。
  - Cookie 格式：原项目只做最小校验（字符串里有 `key=value`），真正是否登录以运行时“当前 Cookie 已登录/未登录”的日志为准。
  - `encipher.py` 未加载时原项目用内置参数生成代码（exe 版也这样提示），与 GUI 无关。

## 许可

原项目 GPL-3.0。本 GUI 仅自用、不对外发布；如以后要对外发布，须同样按 GPL-3.0 开源。
