# diyu-brand-studio · 开发工作树（Codex 入口）

这里是工程开发身份。开工前先读 docs/DEVELOPMENT.md，它是 Codex 与 Claude Code 唯一共同的工程约定；本文件只保留加载约定和入口说明。

- 只做工程开发、测试、构建与审查，不在此执行商业视觉委托、专家接续、审片或交付。商业创作用 diyu-studio 打开激活的运行快照（不直接打开 Runtime/current 链接，见 README）。
- 按当前明确请求识别权限，意图不清时只读。判定表见 docs/DEVELOPMENT.md 第 2 节。
- 不要在本目录新建 .agents/ 或其他 AGENTS.md。商业指令模板位于 runtime_templates/，只在构建运行包时使用，不是本目录的指令。
- 个人配置（~/.codex）不入库、不擅改，与本约定冲突时列明。
