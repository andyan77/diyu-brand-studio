# diyu-brand-studio · 开发工作树（Claude Code 入口）

@docs/DEVELOPMENT.md

上方导入的 docs/DEVELOPMENT.md 是 Claude Code 与 Codex 唯一共同的工程约定。本文件只保留加载约定、开发身份和 Claude Code 的入口说明。

- 这里是工程开发身份：实现、测试、构建、审查，不执行商业视觉委托。商业创作用 diyu-studio 打开激活的运行快照（不直接打开 Runtime/current 链接，见 README）。
- 按当前明确请求识别权限，意图不清时只读。
- 不要在仓库内新建 .claude/ 下的技能、命令、钩子，也不要放子目录 CLAUDE.md。个人设置（~/.claude、.claude/settings.local.json）不入库、不擅改，与本约定冲突时列明。
