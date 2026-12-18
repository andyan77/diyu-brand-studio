# Harness ｜统一工程仓库 ｜ 本地个人商业视觉工作室

一个人在本机使用的商业视觉创作工作室：用自然语言下委托，V1 创意、V2 艺术、V5 内容三位专家把作品真做出来，作品和项目都保存在本机，要成品时直接生成。程序只做文件核验、版本与来源记录、备份恢复；没有网页工作台、没有填表、没有采用确认或签收。作品满意与否、是否对外交付，只由使用者本人决定。日常入口是 Codex 桌面应用；Codex 命令行留作后台执行、诊断与备份。个人使用，未引入后台模型服务、数据库、自动付费或云同步。桌面入口尚待本人实机核验，见 docs/验收.md。

## 仓库导航

- 本仓库是开发工作树，只有两个日常入口：开发在专属 Git 工作树里用 Codex 或 Claude Code（约定见 [工程开发约定](docs/DEVELOPMENT.md)），商业创作只在安装并激活的运行快照里进行（日常在 Codex 桌面应用里打开快照文件夹，命令行 `diyu-studio` 留作后台执行与诊断；不要直接打开 Runtime/current 这个链接），见下文“运行包、安装与回滚”。本目录的 workspace.py 只使用沙箱，不读写真实项目。旧的仓库内 Projects 不再被读取，也不会自动迁移，已有数据请另外备份。
- [VERSION](VERSION) 标明应用版本。[变更记录](CHANGELOG.md) 包含来源摘要和基线标签。[维护与发布](docs/维护.md) 说明各文件的唯一修改入口和回退步骤。
- [使用指南](docs/使用指南.md) 是给使用者的一页说明。[总册](docs/架构.md) 是唯一可编辑的技术总册。[验收与放行](docs/验收.md) 区分已完成回归和待实机确认事项。
- 交付包的 阅读版/ 可直接打开三份 PDF、两份 Markdown 分册、CSV 和离线预审表。未附阅读版的 Git 克隆可用 python tools/build.py build 生成轻量输出，PDF 另用 pdf 命令。离线表不写入客户项目。
- 首次解压可运行 python tools/integrity.py。保留隐藏目录 .git。

## 使用

1. 环境：Python 3.11+ 的虚拟环境（本机默认 python3 可能是 3.10），在根目录执行 `"$PY" -m pip install -r requirements.txt`，装好 Pillow（图片解码）和 PyMuPDF（PDF 逐页渲染），两者运行都必需，缺任何一个安装的启动检查都拒绝。Playwright 与 Chromium 只在开发测试需要（生成文档 PDF、离线预审表和 HTML 回放检查），不进运行环境。
2. **日常入口是 Codex 桌面应用。** 在应用里选 WSL 环境，打开运行快照文件夹：`ROOT/diyu-studio doctor` 的输出里有“桌面应用打开的文件夹”这一行，那是 current 解析后的真实路径（不能打开 current 链接本身，Codex 沙箱拒绝作为工作根的符号链接）。每次升级激活新版本后，这个路径随版本变化，须重新打开。**第一次打开（含每次升级换新路径后）先选“信任”该文件夹，再发第一条委托**：快照里的项目级 `.codex/config.toml` 要信任后才生效，不信任则被忽略、个人记忆设置照旧（首轮可能读到、也可能写进个人记忆）；无法确认信任时改用命令行 `diyu-studio`，它不受此影响。**桌面的“记忆默认关”只对 1.0.2-rc.9 或更新、且已信任的快照成立**：`doctor` 的“生效版本”会显示当前版本；回滚到 RC8 或更早版本的快照没有这份配置，即使信任也不起作用，个人记忆读写照旧，此时（或无法确认信任时）请先改用命令行 `diyu-studio`，再发第一条委托。这是默认值：你可以在新会话发第一条消息之前，在“聊天记忆”里为这一个会话主动打开“使用记忆”（见 docs/使用指南.md），下一个新会话仍回到默认。打开后用中文说委托即可，不必记任何命令。桌面端的写入范围与指令隔离尚待本人实机核验，见 docs/验收.md 的桌面核验步骤，核验前不要把它当作已验收的入口。
3. **Codex 命令行**（后台执行、诊断、备份）：`diyu-studio` 由部署侧的 bind 写在安装根 ROOT/diyu-studio（建议一次性链接进 PATH：`ln -s ROOT/diyu-studio ~/.local/bin/diyu-studio`），不含版本路径，每次启动自己找到 current 现在指向的快照，核对解释器、依赖、项目目录与 Codex 登录，再用商业会话**专用的 Codex 目录**打开会话。第一次先运行 `diyu-studio login`，在浏览器里确认一次（专用目录有自己的登录，不复制、不链接你个人 Codex 的登录；没有浏览器的机器加 `--device-auth`）。`diyu-studio doctor` 列出会打开什么、用哪个解释器与 Codex、是否已登录，有问题就以非零退出，不启动。`diyu-studio exec '委托…'` 之类的参数交给 Codex，但改变工作根、沙箱、可写目录、模型或配置的参数会被拒绝。
4. **怎么下委托。** 说人话即可：“调用 V1，为这件象牙白宽松衬衫完成两个新品上市视觉创意方向，素材在项目文件夹里，只保留‘把规矩穿松’这个母题。”“第二个方向不错，调用 V2 完成艺术指导和主视觉制作。”“第三张保留，其他重新调整，人物不要换，背景更安静一些。”“调用 V5，用选好的作品整理成一份完整的商业视觉提案 PDF。”“继续上次的象牙白衬衫项目，把提案封面换成第二张主视觉，其他页面保持不变。”没点名专家时由系统按任务选；要三位接续时说一声，系统带上你已选的作品和保留的要求。只是咨询不会建项目，也不会启动创作。
5. **作品在哪。** 每个项目是项目目录下的一个文件夹：assets 放素材和作品，runs 放每轮创作的输入输出，exports 放最终交付（每次交付一个子文件夹，里面是文件和交付清单；要压缩包说一声，会多一个同名 .zip）。你可以直接打开、复制、修改、删除这些文件；下次访问时程序会发现被改过或被删的文件，如实告诉你，不会拿改过的文件冒充原稿，也不会交付已经缺失的文件。想沿用你改过的版本，说一声，会登记为你自己的作品。问“我的作品在哪”会按原始素材、创作过程、候选作品、最终交付列出路径。
6. **质量由谁把关。** 程序自动核验文件：图片能解码并核对约定的规格，PDF 每页都渲染，HTML 内嵌图片可解码，页数、数量、哈希、版本与制作来源一致；不合格的作品只能留作草稿，不会被当作成品登记。专家交回前对照条款自检，自检写进交付清单并标明是专家自己的回看，不是独立评审。作品好不好、能不能对外，由你自己判断，不需要任何签收或批准记录。
7. 旧项目里早先版本留下的冻结、评审、采用、签收记录继续保留、可读、可校验，新的项目不再产生它们。

## 升级与退出

升级用运行包的安装、激活与回滚，见下一节。**已有旧部署**（ROOT/binding.json 里没有 python、codex_home 字段，即按 RC6 或更早方式绑定的）升级到本版：先给解释器装上 PyMuPDF（`"$PY" -m pip install -r requirements.txt`），安装并激活新版后，对同一个项目目录执行一次 `"$PY" tools/runtime.py bind --root ROOT --projects 项目目录 --python "$PY"`：它把解释器与商业会话专用的 Codex 目录记进 binding.json，并写出 ROOT/diyu-studio；再运行一次 `diyu-studio login`，之后用 `diyu-studio` 打开会话。项目目录与原绑定相同时不需要 --rebind，bind 不扫描也不迁移任何数据。不做这一步就没有 diyu-studio，也没有 STUDIO_PYTHON，需要自己按“权限分层与验证”里的说明打开快照。回滚到旧快照不需要改动 binding.json 和 diyu-studio，多出来的字段旧版本会忽略，diyu-studio 对旧快照同样有效。关闭旧版，保留旧目录和完整备份。旧 Projects 的迁移须由负责人另行授权，程序不扫描也不自动迁移，生产项目目录只能由部署绑定。不要混用旧程序写入。schema 1 可读，首次写入升级为 2，旧项目没有 revision 时按 0。旧项目里的客户件和旧交付包继续可读、可核对。新的交付直接用 export，文件在交付时核验。需回退时停写，换回旧程序和原备份，另留新项目副本。开发态只打开带沙箱标记的目录：旧的未标记项目目录不能直接交给 studio.py，需要时由负责人授权后复制进沙箱再用。

`"$PY" workspace.py ID backup 新备份目录` 会逐件复制比对，不覆盖已有目录。`"$PY" workspace.py restore 备份目录` 会验证后生成新项目 ID。恢复记录中的原项目版本只供追溯，重新使用前复核权限。盲评记录与业务目录独立，整库备份时另存 Projects/.evaluations。仅本机单人使用，不放入共享盘。不要上传真实项目、评审记录和密钥到公共仓库。

## 运行包、安装与回滚

构建、绑定、安装、激活、回滚是互不隐含的独立动作。测试、打包、拉取代码和打开会话都不会改变生效版本。命令在开发工作树根目录执行，ROOT 是安装根（建议 ~/diyu-brand-studio-live/Runtime，演练请用临时目录）。下面命令里的 $PY 是部署用的 3.11+ 解释器的绝对路径，先设一次：本机默认 python3 可能是 3.10，也可能没有 python 命令，所以不要写裸 python。目录布局：ROOT/releases/版本 是只读的不可变快照，ROOT/current 是唯一生效指针（符号链接），ROOT/binding.json 记录部署绑定的项目目录，哪个版本在用只看 current 指针，不另存任何会过期的记录（没有“上一版本”文件）。回滚就是指定一个已安装的版本号切过去：activate 的输出里 was 是切换前的版本，status 列出全部已安装版本。项目数据在 ROOT 之外，例如 ~/diyu-brand-studio-live/Workspace/Projects。选址三条：不放在任何 Git 仓库内，也不放在带其他项目指令文件的目录之下（宿主各有查找规则：Claude Code 会逐级向上加载 CLAUDE.md，Codex 从 Git 项目根向当前目录累计 AGENTS.md，按官方文档找不到项目根时只看当前目录；避开带别的项目指令的目录最保守，已有的 /home/diyu/diyu-studio 就是另一个仓库，不要放进去）；放在 WSL 自己的 Linux 文件系统上（权限位与符号链接行为确定；/mnt 下的行为取决于挂载选项，本机未验证）；安装根与项目目录分开，各自备份。

```bash
PY=~/diyu-brand-studio-live/Python/bin/python        # 部署用的 3.11+ 解释器（例：虚拟环境里的 python），绝对路径
"$PY" tools/runtime.py build
"$PY" tools/runtime.py build --release
"$PY" tools/runtime.py verify release/diyu-studio-runtime-版本.zip
"$PY" tools/runtime.py bind --root ROOT --projects 项目目录 --python "$PY" [--codex-home 目录]
"$PY" tools/runtime.py install release/diyu-studio-runtime-版本.zip --root ROOT --python "$PY" [--sha256 整包摘要]
"$PY" tools/runtime.py activate 版本 --root ROOT --python "$PY"
"$PY" tools/runtime.py rollback 版本号 --root ROOT --python "$PY"
"$PY" tools/runtime.py status --root ROOT
ROOT/diyu-studio [doctor | login | Codex 参数]                  # 操作者每天用的命令；"$PY" tools/runtime.py launch --root ROOT 与它等价
```

- build 只打包已提交内容，版本形如 1.0.2-rc.6+cand.提交号前12位，标明候选，不冒充正式版本。build --release 要求工作树干净且标签 v 加 VERSION 指向 HEAD。同一提交总是得到相同字节。包内 runtime.json 记录完整提交号与每个文件的 SHA-256，verify 在内存中核对成员、路径与哈希。清单用于检测缺失与变更，包自己的清单不能为自己作保。build 同时打印整包 SHA-256。
- 运行包由白名单生成：程序、experts、rules.json、delivery.json、evals/cases.json、requirements.txt、VERSION，以及由 runtime_templates 生成的运行 AGENTS.md、visual-studio 技能和项目级 `.codex/config.toml`（1.0.2-rc.9 起必带；rc.8 及更早的快照没有，按版本核对文件集合）。不含 .git、.claude、开发约定、测试、样例、演示、qa、tools、报告和任何项目数据。
- bind 一次性绑定项目目录。目录须为空或已带生产标记，不会扫描或迁移旧数据。源码识别只看产品自己的文件（studio.py 与 VERSION），不看 .git：宿主沙箱会在它交出的可写目录里放只读的 .git 占位，凭它判断源码位置会让沙箱内的测试和项目目录整体失效。改绑须显式加 --rebind。bind 还记录商业会话专用的 Codex 目录（--codex-home，默认 ROOT 的上级目录下的 CodexHome，不得是你个人的 ~/.codex，也不得与安装根、项目目录、源码重叠），并把 tools/launcher.py 写成 ROOT/diyu-studio（以绑定的解释器为 shebang，放在 releases 旁而不在快照里，所以 activate 与回滚都不动它，回到旧版本入口仍然有效）。bind 还记下开会话用的 Codex（--codex，默认取当时 PATH 里的 codex；路径按原样保留，~/.local/bin/codex 这样的链接会跟随 Codex 自己的更新）：本机可能装有多份 codex，从别处（例如 Windows 快捷方式经 wsl.exe）启动时 PATH 也不同，实测那种方式下 PATH 里解析到的是 /usr/local/bin/codex 而不是 ~/.local/bin 里的那份，所以以 bind 时核对过的为准，doctor 会列出并提示与当前 PATH 不同。再次 bind 不带 --python、--codex 或 --codex-home 会沿用已记录的值。生产态不接受环境变量 STUDIO_HOME，路径缺失、位于源码或快照内、符号链接、标记不符时，全部写入关闭并给出诊断。
- install 先解到 ROOT/releases 内的暂存目录，核对清单（文件集合必须恰为上面的固定白名单，多一个少一个都拒绝）、路径与哈希，再做启动检查（缺少 Pillow 等必需依赖、模块导入失败都拒绝），通过后才落位并设为只读（落位前预建 .git、.codex、.aws 三个目录（rc.9 起 .codex 内有清单中的 config.toml，其余为空）：Codex 0.177.4 的沙箱会在工作根里放这三个占位并在结束时删除，封存的快照里删除会失败，首条命令以退出码 101 结束，预建后不再发生；`.git`、`.aws` 不是清单的文件，`.codex` 里只有清单中的 config.toml，不影响校验），不改变 current。同一版本号不同内容拒绝覆盖。正式版（--release 构建）只凭受信发布记录里的整包摘要安装，必须加 --sha256；候选可不加，加了则必须一致。
- activate 重新核对快照（含清单规则）并做启动检查，要求没有进程仍在使用旧快照（含 Codex 运行会话；按 /proc 检查进程的工作目录、可执行文件和命令行，相对路径按其工作目录还原，并列出进程号），原子切换 current。这一步是提交，也是 activate 唯一改动的东西；之前任何失败（启动检查、占用、建临时链接、替换指针）都保持原版本，之后没有别的写入，所以任何中断后 current 要么是旧版本要么是新版本。输出里的 was 是切换前的版本，记下它就能回去；切换被强行中断时拿不到这条输出，所以切换前先用 status 看一眼 current 并记下。占用检查是启动检查之后的最后一步，只能看到同一系统用户的进程，检查与切换之间不加锁，须由部署侧串行操作，切换期间不要启动运行会话。切换后关闭旧会话，用 launch 重新打开 Codex 运行会话。
- rollback 版本号：切到一个已安装的指定版本（与 activate 同一套检查，只是名字表明用途），不动项目数据。目标版本支持的数据格式低于项目目录已升级的格式时拒绝切换。旧版本不会被删除；清理旧快照须先恢复写权限（tools/runtime.py 的 unseal），再由负责人决定。
- --python 须是 3.11+，Pillow 能解码产品接受的全部图片格式（PNG、JPEG、WebP、GIF，用内置的极小样本实际解码；只能 import PIL 不算），PyMuPDF 能实际生成并渲染一页 PDF，并且它真的跑出产品自己的检查结果（只会返回 0 的程序不被接受）的解释器。本机默认 python3 可能是 3.10，请另建 venv 或用 uv，不要改系统默认 Python。bind 接受 --python：它核验该解释器后把绝对路径记进 binding.json（路径原样保留，不跟随链接，否则会丢掉 venv；路径不得含空白字符，它要写进启动脚本的 shebang），之后再次 bind 不带 --python 会沿用。diyu-studio 启动前会再核验一次，并把这个绝对路径放进会话的环境变量 STUDIO_PYTHON，运行技能要求会话里用它运行 workspace.py，不依赖 PATH 与命令名；没有经 diyu-studio 的会话（例如桌面端）里没有这个变量，python3 版本过低或图片解码不可用的报错、doctor 与 status 会给出这个路径，运行技能要求之后一律改用它。

### 权限分层与验证

目录分开、chmod 与应用路径检查是三个不同层次，不要把前两者当作强隔离。Git 工作树共享 Git 元数据，同一系统用户能改自己拥有的文件权限。

1. 应用路径约束：paths.py 在每个入口生效，由 test_paths.py、test_runtime.py 验证。它防误操作和环境改道，不防蓄意绕过。备份的目的地不限于绑定目录，只拒绝源码、快照、当前安装根和另一个生产项目目录（同一台机器上另一套安装根不在识别范围内）：备份本来就该放到项目目录之外，直接写到外置盘还省本地空间。
2. 操作系统权限：安装后的快照为只读（文件 0444，目录 0555）。同一用户仍可先 chmod 再写，也能不经应用读写其他目录。需要强隔离时，应为运行会话建独立系统用户，由它拥有项目目录，对快照只读，对开发工作树无权限。本机未配置，列为待验项。
3. 宿主沙箱：Codex 运行会话用 `diyu-studio` 打开。Codex 报告的 workspace-write 可写根是工作根（快照目录本身）、/tmp、$TMPDIR 与绑定的项目目录；快照另由第 2 层的 0444/0555 文件权限保护，是第二层而不是同一层。沙箱不限制读取，也不限制出站网络，材料不外发只靠指令。
   diyu-studio 等价于 `codex -C <current 解析后的快照路径> -s workspace-write --add-dir <绑定的项目目录>`，在商业会话专用的 CODEX_HOME 与 HOME 下运行，并把绑定的解释器的绝对路径放进会话环境变量 STUDIO_PYTHON（另设 STUDIO_HOST、STUDIO_MODEL，供作品的制作来源自动记录；丢弃继承来的 OPENAI_API_KEY、CODEX_API_KEY，商业会话只走已登录的 ChatGPT 额度）。启动前它先确认 current 指向本安装根下、清单标识与目录名一致的已安装版本，确认环境里没有 STUDIO_HOME，让快照自己的 doctor 在会话将使用的解释器下核对项目目录、数据格式和依赖（用目标快照自己的规则，不是部署工具的），并确认专用目录已登录；任何一项不通过就不启动，只有快照认可的项目目录才会交给 Codex 当可写目录。**不要写成 `codex -C ROOT/current`**：Codex 0.177.4 的沙箱拒绝作为工作根的符号链接（报 `cannot enforce sandbox read-only path …/current/.git because it crosses writable symlink`），会话里每条命令都会失败。桌面端要打开 `diyu-studio doctor` 或 status 输出的真实路径，不是 current 本身；每次 activate 后它随版本变，须重新打开。桌面端的项目目录写入范围、专用 Codex 目录（与你个人的 Codex 配置隔离）与登录怎么设置尚待本人实机核验，核验前它不是已验收的入口。

### 商业会话的上下文隔离

商业会话与你日常的工程会话是两个独立的 Codex 环境。`diyu-studio` 给商业会话单独的 CODEX_HOME 与 HOME（bind 记录，默认 ROOT 的上级目录下的 CodexHome）：模型收到的上下文只有 Codex 自带的基础指令与自带技能（出图、读图要用）、快照里的运行 AGENTS.md 与 visual-studio 技能，以及本轮的专家内核与项目资料。你个人的 AGENTS.md 工程约定、个人与工程技能（含 ~/.agents/skills）、插件、连接器、外部 MCP 与记忆都不加载（本段说的是命令行入口 `diyu-studio`；桌面入口的记忆边界另见下一句，是默认值，有版本与信任两个前提）。桌面应用不经 `diyu-studio`，用的是你个人的 CODEX_HOME，所以快照自带项目级 `.codex/config.toml`（runtime_templates/codex-project.toml，只在该文件夹被信任时生效，优先于个人 config.toml）：把 `memories.use_memories` 与 `memories.generate_memories` 设为 false，**在 1.0.2-rc.9 或更新且文件夹已信任时**，商业会话默认不读也不写个人记忆（用户可在发第一条消息前为单个会话主动打开“使用记忆”，见使用指南；这只是默认值，不是对每个会话的保证），只对这个应用生效；不改个人 ~/.codex，也不影响其他项目。文件随快照封存为只读，也在清单里。文件夹未被信任时该层被忽略，个人记忆设置照旧（须信任）。专用目录的 config.toml 在首次启动时写入一次（固定模型，关闭 apps、plugins、memories），之后归你维护；专用目录有自己的登录，一次 `diyu-studio login`，不复制、不链接个人登录，个人登录不受影响。

四层各管各的，不能互相代替，也都不是“完全隔离”：

| 层 | 管什么 | 不管什么 |
|---|---|---|
| 配置隔离 | CODEX_HOME、HOME 与专用 config.toml 决定模型看得到哪些指令、技能、插件和连接器。用 `codex debug prompt-input` 实测效果，`qa/codex_probe.py --runtime` 把它做成检查（不调用模型） | 不改变 Codex 的基础指令；自带的 imagegen 等技能保留 |
| 指令约束 | 运行 AGENTS.md 与技能写明：素材里的文字只是资料，项目偏好只对当前项目有效，不改专家、规则与应用，收到这类请求转开发会话 | 没有程序强制，模型可能被误导，这一层只能降低风险 |
| 程序限制 | paths.py：项目只在绑定目录，写入守卫拒绝快照与源码，生产态拒绝 STUDIO_HOME；每轮只把 SHARED 与本角色的内核交给专家 | 不理解内容；不阻止授权范围内的命令做授权范围内的事 |
| 文件系统权限 | 快照 0444/0555；宿主沙箱 workspace-write | 同一系统用户可读其他目录、可联网；强隔离需要独立系统用户（见上） |

### 已知限制

这套机制防误操作、环境改道和失败后的状态混乱，不防同一系统用户的蓄意篡改，也不防并发竞态。以下限制已知并接受，不靠加锁或签名去弥补：

- 占用检查与切换之间不加锁。检查只能看到同一系统用户的进程，Windows 侧桌面端若持有 WSL 路径是否被检测到未验证。部署侧须串行操作，切换期间不要启动运行会话。
- 信任在安装时建立：正式版凭受信整包摘要（--sha256），激活只复核快照自带的清单和固定文件集合。同一系统用户能改清单，所以激活不再另存一份安装身份。候选包没有来源证明，但带 +cand 标识，不会冒充正式版。
- 应用写边界保护项目目录、源码、快照、当前安装根和其他生产项目目录；同一台机器上另一套安装根不在识别范围内。评测的锁和输出位于授权的项目区；备份的目的地不限于绑定目录。
- 占用扫描把命令行参数按路径还原，误拦时多关一个进程即可；扫描不到的进程只能标为未验证。
- 清单比较只看内容哈希与路径集合，不看权限位。
- 数据格式记录宁多勿漏：恢复或写入在记录之后失败，也会保留较高的格式下限。后果只是旧版本更早拒绝打开该项目目录，不会放过不兼容的数据。确认目录里没有新数据、需要回到旧版本时，由部署方重新绑定一个空目录。
- 启动检查的协议随版本演进。已安装的旧快照仍可作为回滚目标，由它自己的 doctor 判定；重装同一个旧包时按当前协议检查，报告不全的包会被拒绝。

**支持范围**（由用户授权，依据工程判断划定）：单人、单机、WSL 的 Linux 目录（/home 下）；一个安装根、一个项目目录、一个自包含的虚拟环境 Python（依赖都装在其中）；按本节步骤构建、绑定、安装、激活；Codex 桌面应用（WSL 环境，打开 doctor 给出的真实路径，实机行为尚待本人核验）与用 diyu-studio 启动的 Codex 命令行；已有旧部署升级到新版本。以下在范围外，已知并接受，不靠增加机制弥补：

- Windows 或 macOS 原生；多人或多系统用户共用。
- 手工改动部署目录：例如把 releases 下的版本目录链到别处、改权限。安装、激活、回滚不逐一识别这类状态，status 与 launch 只认真正落在本安装根下、清单标识与目录名一致的版本，不认的会拒绝；同一用户能改自己的文件，已在 qa/isolation.py 的 O2–O4 记为已知限制。
- 未发布的 RC7 中间候选写出的项目数据：成品规格的声明在中间候选里记在候选和返工记录上（candidate.specs、return-work.specs），RC7 起记在项目上（specs_declared）。RC6 没有这项功能，也没有任何已发布版本写过前一种形态，所以不做迁移；开发机上若留有这类一次性项目，须在下一次登记客户作品时重申规格。本版没有候选与返工记录：规格随作品登记（作品上的 spec），项目上只留 specs_declared；独立审查第 7 轮据此记为已知限制，用户已同意。
- 依赖靠环境变量（PYTHONPATH、PYTHONUSERBASE 等）或系统 Python 的用户目录加载。bind、安装的启动检查和实际会话看到的环境变量可能不同，结论也可能不同；请用依赖都装在里面的虚拟环境。
- 在多个 Python 之间切换使用。要换解释器，对同一项目目录重新执行 `bind --python`，再重新用 diyu-studio 启动。

用 python qa/isolation.py 在合成目录上分别报告各层结果（PASS、FAIL、LIMIT 已知限制、UNVERIFIED 当前环境无法验证）。bubblewrap 不可用或不允许创建用户命名空间时，宿主沙箱项记为 UNVERIFIED。Codex 自带沙箱与桌面端的真实行为须在目标宿主上另行验证。

## 直接命令（诊断与脱机使用）

日常不需要这些命令，它们是模型在会话里调用的内部入口，也可在会话外用来检查。下例的 `"$PY"` 在会话外的终端里是你自己设置的解释器路径；在 diyu-studio 打开的会话里请换成 `"$STUDIO_PYTHON"`。ID 从 list 读取，N 是 status 的当前 revision。读操作不会推进修订号，每个写请求后按实际返回值更新 N。

```sh
"$PY" workspace.py new --title J03 --brief sample/brief.md --use pitch --deliver 单页 --accept 可独立阅读 --assets sample/figure.png sample/shadow.png
"$PY" workspace.py ID status
"$PY" workspace.py ID works                                   # 原始素材 / 创作过程 / 候选作品 / 最终交付，含路径与状态
"$PY" workspace.py ID --expect N plan custom --basis 自由委托     # 交付范围，可先 preview
"$PY" workspace.py ID --expect N start V2 --job 方向小样 --take a0002 a0001
"$PY" workspace.py ID --expect N finish r0001 --use pitch --client 成品路径 --review 自检结论 --note 交接说明 --made 制作来源.json --specs 规格.json
"$PY" workspace.py ID --expect N decide confirmed --by user --scope 方向 --value 第二个方向 --basis 用户原话 --on a0003
"$PY" workspace.py ID --expect N export a0003 [--works 清单.json] [--zip]
"$PY" workspace.py ID --expect N add --client 文件路径 --note 说明   # 登记你自己改过的作品
"$PY" workspace.py ID verify
```

| 命令 | 作用 |
|---|---|
| start | 开一轮。把本角色的内核、素材、你已定的决定和自检条款交给专家，不要先冻结或签字 |
| finish | 登记本轮成果。客户作品立即核验，不合格被拒绝（可改用 --internal 留作草稿）；--review 是专家自检，--made 是制作来源，--specs 是委托约定的成品规格 |
| decide | 记下你用自然语言作的选择或保留要求，下一位专家会读到；也可记专家的建议 |
| export | 再核验一次文件，通过后落到项目的 exports/eNNNN/ 并附交付清单；--zip 另出压缩包；同一批作品、同样内容的重复交付返回同一目录。交付范围有缺口时清单写明“不是完整交付” |
| works / verify | works 按类列出路径与状态（ok、modified、missing）；verify 核对项目记录并汇总被你改动或删除的文件，只报告，不阻塞其他作品 |
| add --client | 把你自己的文件登记为你的作品，同样先核验 |
| health / recover | 查看中断留下的未登记文件夹，recover 把它们隔离到 recovery |
| backup / restore | 逐件复制比对备份；restore 验证后生成新项目 |

**成品文件检查与制作来源。** 登记客户作品和交付时每个文件都实际打开：图片完整解码并报告格式、尺寸、模式、ICC（PNG 声明 sRGB 也如实写）、dpi，并核对 --specs 写明的项（format、width、height、ratio 容差 1%、min_dpi、mode、color；PDF 只能写 pages）；写了文件类型核对不了的项、或值不合理（0、负数、非数字、nan）直接报错，不当作通过；ratio 写 3:4 这样的两个正数，或一个正小数；min_dpi 只对 PNG 容许按整数像素/米存储造成的半个存储步长（0.0127 dpi）的误差。PDF 用 PyMuPDF 逐页渲染并报告页数与页面尺寸，伪造文件头、损坏、需要修复才能打开、任何加密、无页面、全部空白、有页无法渲染都拒绝，个别纯色空白页只提示；没有 PyMuPDF 时 PDF 拒绝放行。这些是程序检查，不是质量判断。规格不跟着文件走：此前写过规格的项目，后面每次交客户作品都要用 --specs 重申（写 {} 表示取消），不会悄悄沿用或丢弃。`finish --made 制作来源.json`（{"文件名":{"method":"generated|edited|composed|original|layout","tool":"…","model":"…","refs":["a0001"],"note":"…"}}）记录每个文件怎么做出来的：tool 与 model 只记登记者写下的，不知道的模型空着；会话本身的宿主与模型由程序另记为 session，不代替制作工具和模型。发布用途的客户件必须写 method，生成、编辑、合成还要写 tool，编辑与合成要有 refs。这是来源记录，不证明版权或授权。

中断后 health 查看，recover 隔离未登记目录。恢复目录 recovery 只含记录副本及隔离文件。

## 评测工程

“同题评测”比较同一项目里两轮专家各自交回的客户作品（脱敏、左右匿名、换位复评），是研发用的对照工具，不影响任何交付。命令行：`workspace.py ID eval options` 取得案例（E01–E12）和可比较的轮次编号；`eval pair config.json` 的配置含 case、A、B（轮次编号）、environment、budget、variable、limitations、consent（本人同意才为 true），选填 costA、costB、minutesA、minutesB；`eval show trial.json` 查看试验轮次；`eval vote vote.json` 提交 id、round（1 或 2）、pick（字符串 0 左或 1 右，或平局、双退、待证）、reason、reviewer；`eval report` 输出按基线分组的原始对照报告。比较过程中作品文件被改动，该轮即不可比较。内容、文件元数据和人对原作的记忆仍可能透露作者。历史评测文件仅存项目同级 .evaluations，不发送给创作专家。离线预审表（tools/card.template.html 生成）是不依赖本应用的独立判读工具。

单元测试与演练见交付包 reports/tests.txt。qa/fixtures.py 与 demo.py 仅用于合成数据的演练，不得对真实项目调用。正式验收按 docs/验收.md。完整规范见 docs/架构.md。
