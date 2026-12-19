# 环境安装

如果项目已经有自己的启动器和测试流程,则本文档不适用.

需要询问用户两件事:
- 引擎版本（stable tag，如 `4.8-stable`；不再支持 beta / rc 等 flavor）
- 是否用 C#/.NET(dotnet)

把本技能的 `project-template/` 拷到仓库根。
如有文件覆盖,仔细斟酌,有必要时询问用户. 重点是部署一键启动编辑器、一键启动游戏和一键测试,即保障`.engine.py`、`.engine_play.py`和`.engine_test.py`功能通畅.`.engine.py`无参数打开编辑器,有参数时转给引擎;`.engine_play.py`直接启动游戏.

## 编辑器插件：Pull Requests（复制进仓，不用 submodule）

初始化时把 [godot_pull_requests](https://github.com/EEEEEEEEthan/godot_pull_requests) **整仓内容复制**到 `addons/godot_pull_requests/`（仓库根即插件根，含 `plugin.cfg`）。**不要用 git submodule。**

```bash
# 临时检出后复制，再删临时目录；不要 submodule add
git clone --depth 1 https://github.com/EEEEEEEEthan/godot_pull_requests.git /tmp/godot_pull_requests
mkdir -p addons
rm -rf addons/godot_pull_requests
cp -R /tmp/godot_pull_requests addons/godot_pull_requests
rm -rf addons/godot_pull_requests/.git addons/godot_pull_requests/tests
rm -rf /tmp/godot_pull_requests
```

Windows PowerShell 等价：

```powershell
$tmp = Join-Path $env:TEMP "godot_pull_requests"
if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
git clone --depth 1 https://github.com/EEEEEEEEthan/godot_pull_requests.git $tmp
New-Item -ItemType Directory -Force -Path addons | Out-Null
if (Test-Path addons/godot_pull_requests) { Remove-Item -Recurse -Force addons/godot_pull_requests }
Copy-Item $tmp addons/godot_pull_requests -Recurse
Remove-Item -Recurse -Force addons/godot_pull_requests/.git -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force addons/godot_pull_requests/tests -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force $tmp
```

复制后在 `project.godot` 的 `[editor_plugins]` 启用：

```ini
[editor_plugins]

enabled=PackedStringArray("res://addons/godot_pull_requests/plugin.cfg")
```

（若已有其它插件，把该路径追加进现有 `PackedStringArray`，不要覆盖。）插件源进仓后随项目提交；日后要升级再重新复制覆盖同目录。

不需要额外下载引擎或导出模板。版本、是否用 .NET 和安装目录都写在 `project.godot` 的 `[engine_host]`；`version` / `install_directory` / `dotnet` 缺失时用默认值 `4.8-stable` / `~/godots` / `"false"`。只支持 stable：`version` 直接写 GitHub release tag（如 `4.8-stable`）。`.engine.py` 发现本机没有对应引擎时会从 `github.com/godotengine/godot/releases` 下载到 `install_directory`（stderr 打进度）。`.engine_test.py` 发现没有对应导出模板时会自己下载到 Godot 默认目录（Windows 为 `%APPDATA%\Godot\export_templates\<版本>\`）。

## C#/.NET 是安装时勾选项

用户说用 C#/.NET 时, 把 `[engine_host] dotnet` 改成 `"true"`（模板默认是 `"false"`，字段一直留在文件里, 随时可切）。勾选后的差异：

- 引擎改下 mono 版（`Godot_v<version>_mono_win64.zip` 等 GitHub 附件），装到 `<install_directory>/<version>-dotnet/`，与标准引擎并存，互不覆盖。
- 导出模板改下 `Godot_v<version>_mono_export_templates.tpz`。
- `.engine_test.py` 在导出前先跑一次 `--build-solutions`：全新检出既没有 C# 程序集也没有全局类缓存，不构建的话 GDScript 会解析不到 C# 的 `[GlobalClass]`。

dotnet 只影响引擎、导出与构建。测试脚本仍然是 `tests/` 下的 GDScript（`smoke` 等），不依赖 C#。
