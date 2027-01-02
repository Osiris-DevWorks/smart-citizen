# 智慧公民 — 法律与合规

本页面在一处汇总了智慧公民所有的法律、许可及数据处理披露信息。如果此处内容与可执行文件旁附带的 `LICENSE` 或 `NOTICE` 文件有冲突，以那些文件为准。

## 星际公民 / Cloud Imperium 致谢声明

智慧公民是《星际公民》的**非官方社区工具**。它并非由 Cloud Imperium Games（CIG）或 Roberts Space Industries（RSI）开发、认可、赞助或以任何方式关联。智慧公民遵循 CIG 针对粉丝制作内容和工具的“由社区制作”准则。

**Star Citizen®**、**Roberts Space Industries®** 和 **Cloud Imperium®** 是 Cloud Imperium Rights LLC 和 Cloud Imperium Rights Ltd. 的注册商标。所有《星际公民》游戏数据，包括 `Data.p4k` 的内容、飞船和组件模型、物品名称、任务文本及背景设定，均为 Cloud Imperium Rights LLC 的知识产权。

除叠加层显示的舰船图片和厂商标志（见*捆绑的第三方软件*）外，智慧公民不会重新分发任何 CIG 或 RSI 的内容。该应用读取的是**你本机上自己已授权的《星际公民》安装文件**，并将用户自定义的字符串写回同一安装目录。任何 CIG 拥有的内容都不会通过智慧公民离开你的电脑。

## 智慧公民许可证

智慧公民是采用 **Apache 许可证 2.0 版** 授权的开源软件。你可以在 [apache.org/licenses/LICENSE-2.0](https://www.apache.org/licenses/LICENSE-2.0) 获取许可证副本。完整的许可证文本随附于可执行文件旁的 `LICENSE` 文件中，源代码可在 [GitHub 仓库](https://github.com/Osiris-DevWorks/smart-citizen) 获取。

除非适用法律要求或经书面同意，根据本许可证分发的软件是按“**原样**”提供的，不附带任何明示或暗示的保证或条件。有关许可证下权限和限制的具体规定，请参阅许可证原文。

## 捆绑的第三方软件

智慧公民的安装程序中捆绑了以下第三方软件。每项的完整署名文本均位于可执行文件旁的 `NOTICE` 文件中。

- **unp4k / unforge** —— 捆绑于 `assets/unp4k/`，即 `unp4k.exe` 和 `unforge.exe`。Osiris DevWorks 提供自己的分支（[odw-fast-unp4k](https://github.com/Osiris-DevWorks/odw-fast-unp4k)），基于原始的 [dolkensp/unp4k](https://github.com/dolkensp/unp4k) 项目，带有并行提取和性能改进。用于解包 `Data.p4k` 并将 DataForge 实体文件转换为 XML。采用 **MIT 许可证**。
- **PyQt6** —— 图形界面框架，由 Riverbank Computing 提供。非商业分发采用 **GNU 通用公共许可证 v3（GPL-3.0）**；Riverbank 也提供商业许可。智慧公民是免费的开源社区工具，符合 GPL-3.0 条款。
- **lxml** —— XML 解析库，由 lxml.de 提供。采用 **BSD-3-Clause 许可证**。
- **grpcio** —— gRPC 库，由 gRPC Authors 提供。采用 **Apache 2.0 许可证**，仅在你开启时用于游戏自身的遥测数据流。
- **叠加层主题字体**：Audiowide、Cinzel、Exo 2、Jura、Krona One、Metal Mania、Michroma、Orbitron、Oswald、Rajdhani、Righteous、Russo One、Stardos Stencil 和 Teko，随飞船制造商主题打包在 `assets/fonts/makers/`。每种字体均采用 **SIL Open Font License 1.1**，许可文本放在旁边。这些主题显示的制造商名称和标志是 Cloud Imperium Rights LLC 的 Star Citizen 商标，在此作为粉丝内容使用。
- **飞船制造商标志**：叠加层和平板视图显示的标志，捆绑于 `assets/sco_logos/`。这些标志是 Cloud Imperium Rights LLC 的 Star Citizen 商标，在此作为粉丝内容使用。
- **segno** —— 二维码库，由 Lars Heuer 提供。采用 **BSD 3-Clause 许可证**，仅用于绘制叠加层标签页中平板视图的二维码。
- **PyAV** 和 **FFmpeg**（含 x264）— 视频库，由 PyAV 项目以及 FFmpeg 和 x264 开发者提供。PyAV 依据 **BSD 3-Clause 许可证** 使用，FFmpeg 和 x264 依据 **GNU 通用公共许可证 v2 或更高版本** 使用，仅用于写入 Citizen Guard 的屏幕片段。
- **舰船俯视图**：叠加层“舰船”标签页在护盾显示中绘制的每艘舰船的俯视图片，捆绑于 `assets/ship_tops/`。舰船渲染图由 [Starjump Fleetviewer](https://hangar.link/fleet/canvas) 惠允提供，经由 Osiris DevWorks 的 Battlestations。舰船本身是 Cloud Imperium Rights LLC 的《星际公民》内容，在此作为粉丝内容使用。
- **安全公民语音**：捆绑于 `assets/sounds/safe_citizen/` 的语音警报，事先使用 hexgrad 的 Kokoro 语音合成模型（英式女声、英式男声和美式女声，采用 **Apache License 2.0**）以及 Supertone 的 Supertonic 语音合成模型（美式男声，采用 **OpenRAIL-M 许可证**）生成。智慧公民只播放这些录音，不捆绑任何一个模型。

由 PyInstaller 捆绑的 Python 标准库及其他运行时依赖项各自拥有自己的许可证；请参阅 Python 软件基金会许可证 [docs.python.org/3/license.html](https://docs.python.org/3/license.html)。

## 隐私与数据处理

智慧公民是一款**本地桌面应用程序**。它不会将你的编辑内容、`user.ini`、`base.ini`、自定义内容或电脑中的任何其他内容传输到 Osiris DevWorks 或任何第三方运营的服务器。

### 保留在你电脑上的内容

一切内容。你的本地化编辑、备份、应用设置和 DataForge 缓存均仅存放在你的本地磁盘上：

- **设置** —— 默认安装方式下位于 Windows 注册表 `HKEY_CURRENT_USER\Software\Osiris DevWorks\Smart Citizen`；便携版则位于可执行文件旁的 `config.json`。
- **用户编辑内容与备份** —— 默认位于 `文档\Smart Citizen\{频道}\`（可在配置标签页中修改；便携版则使用 `<可执行文件目录>\data\`）。
- **DataForge XML 缓存** —— `%LOCALAPPDATA%\Smart Citizen\{频道}\cache\dataforge\`。
- **崩溃转储与手动导出的日志** —— `文档\Smart Citizen\logs\`（或便携版对应位置），仅在应用崩溃或你在日志标签页点击“导出”时才会写入。
- **智能同步（Smart Sync）** —— 仅在你开启时。智慧公民会把你已拥有的蓝图、字符串修改和设置写入你在配置选项卡中选择的文件夹，并从中读取你其他电脑的文件。如果该文件夹是云文件夹（OneDrive、Dropbox、Google 云端硬盘），文件由该服务复制；智慧公民本身不发送任何内容。

### 通过网络传输的内容

智慧公民仅在以下八种情况下发出出站网络请求：

- **更新检查** —— 大约每 6 小时向 `api.github.com/repos/Osiris-DevWorks/smart-citizen/releases/latest` 发送一次小型的未经身份验证的请求，以比较已安装版本与最新 GitHub 发布版本。仅返回发布元数据（标签名称、发布页面地址）；不会发送任何智慧公民的状态数据。
- **语言下载** —— 当你切换到非英语语言时，智慧公民会从配置的地址下载该语言社区翻译的 `global.ini`（默认来自 [Dymerz/StarCitizen-Localization](https://github.com/Dymerz/StarCitizen-Localization) GitHub 仓库）。下载内容会在本地缓存；你机器上的任何内容都不会被发送出去。
- **用户自定义的远程来源** —— 如果你在配置标签页中配置了指向 `http(s)://` 地址的数据来源，智慧公民会在刷新源文件时获取该地址。默认情况下，这仅适用于 `global` 来源的 GitHub-raw 地址形式；自 v1.0 起，标准配置改为从你本地的 Data.p4k 提取内容中读取 `base.ini`。
- **SCO 物品查找商店列表** — 在开启物品查找分区并运行覆盖层时，Smart Citizen 会从 [UEX](https://uexcorp.space) 的 API（`api.uexcorp.uk`）下载商店和物品价格列表，最多每 12 小时一次。这只是两个仅携带应用名称和版本的简单请求，不会发送你电脑上的任何内容。列表会缓存在本地。在覆盖层标签页关闭物品查找即可停止。
- **SCO 商品标签页价格** — 在悬浮层开启商品部分运行期间,Smart Citizen 会从 [UEX](https://uexcorp.space) API(`api.uexcorp.uk`)下载商品价格、交易终端和飞船货舱大小,最多每小时一次,或在你点击刷新时下载。当你设置位置或按最近排序时,它还会向 UEX 请求交易终端两两之间的距离,每对一个小请求,并保存 30 天。请求只包含应用名称、版本和终端编号;你的余额、飞船和位置都留在你的电脑上。所有内容都缓存在本地。在悬浮层标签页关闭商品部分即可停止。
- **SCO 行政机库计时器** — 在悬浮层开启信息部分运行期间,Smart Citizen 会从 [exec.xyxyll.com](https://exec.xyxyll.com)(Xyxyll 的行政机库计时器,MIT 许可证)读取机库计时器的设置,最多每 6 小时一次。这是一个只携带应用名称和版本的简单请求;不会发送你电脑上的任何内容。设置会缓存在本地,上方的世界时钟只使用你电脑的时钟。在悬浮层标签页关闭信息部分即可停止。
- **Battlestations 账户关联** —— 仅当你在叠加层标签页点击 **关联账户** 时。浏览器会打开 Battlestations（`battlestations.osiris-devworks.com`，由 Osiris DevWorks 制作），你在那里用 Discord 登录并点击“允许”；智慧公民从不接触你的 Discord 登录信息。之后它会保存一个用你的 Windows 账户加密的关联密钥，该密钥不会进入设置备份或 Smart Sync。关联期间，破碎解算会向 `api-battlestations.osiris-devworks.com` 请求你为当前采矿船保存的配置，每次会话每艘船一次；请求只包含密钥和飞船名称。在叠加层标签页点击 **取消关联**，或在网站的已关联应用中，即可删除该密钥。
- **舰船标签页配装** —— 仅当叠加层运行且“舰船”标签页和游戏遥测都已开启时。每次会话中你第一次驾驶某艘舰船时，智慧公民会向 `api-battlestations.osiris-devworks.com` 询问该舰船的配装：已关联时为你保存的配装，否则为出厂配置。请求只包含舰船名称，已关联时另含关联密钥。关闭“舰船”标签页即可停止。

### 智慧公民叠加层

叠加层在你启动它之前一直处于关闭状态。运行时，它读取的所有内容都留在你的电脑上：

- **屏幕** — 它截取采矿扫描仪读数周围的一小块区域，用来读取信号数值。“设置扫描区域”窗口中的 **自动检测** 会在整个屏幕上查找数字。截图只在内存中读取，不会保存。
- **Game.log** — 它读取 Star Citizen 的日志，以找到你获得的蓝图。
- **Windows** — 它询问 Windows 哪个窗口在最前面以及鼠标指针是否显示，以便你瞄准时抽屉让点击穿透到游戏。它还会询问游戏在哪个屏幕上。叠加层标签页打开时也会询问这一点，随 Star Citizen 启动的 **自动启动** 也会询问，以便知道游戏何时启动和关闭。
- **窗口模式** — 叠加层标签页读取你游戏配置文件中保存的窗口模式，以便在游戏未设置为无边框（Borderless）时提醒你。
- **抽屉热键** — 仅在你设置了热键时。当 Star Citizen 在最前面时，它询问 Windows 热键的按键是否被按下，只有在按下时才询问 Ctrl、Alt、Shift 和 Win 键。它不询问任何其他按键，也从不接收你输入的内容。

它从不读取游戏内存，也从不挂钩或注入游戏。除非你开启 **启用游戏控制**（见下文），否则它不会向游戏发送任何内容。

叠加层标签页中的 **启用游戏遥测** 在你开启之前一直关闭。开启后，智慧公民会在每个已安装频道的 Star Citizen `user.cfg` 中添加三行（关闭则将其移除），并在叠加层运行时读取游戏自身在本机提供的遥测数据流（127.0.0.1，端口 2942），用来填写抽屉中的舰船、玩家和信息标签页，以及平板视图的标签页。仅就这个开关而言，它只读取该数据流，从不向游戏发送任何命令。除了 **平板视图** 在你自己的网络上显示的内容之外，读取的任何内容都不会离开你的电脑。 在星际公民 5.0 中，它每次连接时还会从你的游戏档案读取数据流的口令，并且只发送给这台电脑上的游戏。你在叠加层标签页粘贴的口令保存在这台电脑上智慧公民的设置中，从不导出或同步。

**安全公民（Safe Citizen）** 只在你点按平板上的按钮时才会请求游戏执行操作：“退出量子”向游戏的遥测数据流请求游戏自身的 `v_toggle_qdrive_engagement` 操作，“关闭电源”请求 `v_power_set_off`，每点按一次只请求一次。它绝不会因为遥测或屏幕显示的内容而发送任何东西，也不发送按键或其他输入。安全公民开启时，即使叠加层已停止，它也会读取遥测数据流（在“启用游戏遥测”开启时）。为了显示你自己的按键，它会读取保存在你游戏配置中的按键绑定（`actionmaps.xml`）。为了发现拦截，飞行时它大约每秒截取一次你在屏幕上设置的框，并在你的电脑上用 Windows 自带的文字识别读取。截图不会保存，也不会发送到任何地方。

**Citizen Guard** 在你开启之前是关闭的。开启期间，它每隔几秒询问 Windows 哪些程序连接到游戏的遥测端口（127.0.0.1:2942），以及每个程序的文件和签名者，并读取 `user.cfg` 和你的游戏配置文件以获取遥测设置。开启按键检查时，它只询问 Windows 你绑定到断电、弹射和自毁的键和摇杆按钮是否按下，不询问其他任何键。开启保存片段时，它在内存中保留游戏画面的最后几秒。事件、片段和你信任的程序都留在这台电脑上，位于 `Documents\Smart Citizen\incidents` 和 Smart Citizen 的设置中；不会向任何地方发送任何内容，附加什么到 CIG 客服工单由你决定。只有在你按下“修复”或“关闭”时它才会更改 `user.cfg`，只有在你按下“关闭程序”时它才会关闭程序。

叠加层标签页中的 **启用游戏控制** 在你开启之前一直关闭，并且还需要在游戏自身的选项中打开 **Game Telemetry Actions**。开启后，你可以从叠加层使用舰船、采矿、打捞和第一人称控制，例如起落架、舱门、电源、飞行辅助、开火设置、着陆请求、对接和启动量子航行。智慧公民只在你使用某项控制时才发送它，从不自行发送，并且只通过游戏在这台电脑上提供的数据流发送。它不发送按键或鼠标输入，也不能开火、弹射或自毁。

叠加层标签页中的 **平板视图** 在你开启前保持关闭。开启且叠加层运行时，Smart Citizen 会从这台电脑（端口 8765，或下一个空闲端口）以网页形式向你本地网络中的平板、手机和其他电脑提供抽屉的标签页。此网络上的任何人都可以打开该页面，看到抽屉显示的内容（开启游戏遥测时也包括你的钱包和位置），并像在抽屉中一样使用。没有任何内容发送到互联网。除非你也开启 **在平板视图中启用游戏控制**（在你开启前保持关闭），否则页面无法使用游戏控制。开启后，该网络上的任何人都可以使用它们。

### 智慧公民**不会**做的事

- 不进行任何形式的遥测、分析或使用情况报告。
- 不收集、存储或传输任何个人身份信息。
- 不进行后台数据上传。
- 不向远程服务器自动上报崩溃——崩溃转储**仅在本地**写入 `文档\Smart Citizen\logs\`。如果你想为 Bug 报告分享一份，需要你自己手动复制粘贴该文件。
- 没有账号、没有登录、没有远程身份。

如果你发现有与上述内容不符的行为，请在 [github.com/Osiris-DevWorks/smart-citizen/issues](https://github.com/Osiris-DevWorks/smart-citizen/issues) 提交 Bug 报告。

## AI 使用声明

智慧公民的部分源代码是在 Anthropic 的 AI 编程助手 **Claude** 的协助下编写的。生成的代码在合并前**由人类维护者审阅并批准**——AI 不会直接提交代码，其待遇与任何其他代码贡献相同：经过阅读、测试后再基于其本身价值决定是否采纳。

具体而言：

- AI 协助加速了生成器、分类器、重构和测试的开发；由 AI 协助编写的提交在提交信息中带有 `Co-Authored-By: Claude` 尾注，因此历史记录可供审计。
- 所有《星际公民》游戏数据解析逻辑、任务分类和字符串处理规则均由人类维护者设计，并针对真实的 DataForge 缓存样本进行验证。
- 智慧公民的部分界面和文档翻译是 AI 生成的占位翻译，直到有人类翻译到来为止。这些内容会按语言、按字符串在 `languages/TRANSLATIONS.md` 中进行追踪，并在人类翻译完成后被替换。现有的人类翻译永远不会被 AI 修改。
- **应用程序本身不包含任何 AI 或机器学习功能。** 智慧公民不捆绑任何模型，运行时不调用任何 AI 服务，也不会将你的编辑内容或《星际公民》游戏数据传输给任何 AI 提供商。
- 安全公民的语音台词是在发布前用语音合成模型生成的（见上方致谢）。应用只播放这些录音，不运行任何模型。

## 报告法律相关问题

如果你认为智慧公民侵犯了你持有的版权、商标或其他权利——或者你对该应用如何处理你的数据有疑问——请提交 issue，或通过 [Osiris DevWorks Discord](https://discord.gg/BNzRegKZ7k) 联系维护者。
