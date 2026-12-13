# Codex Instructions

- 作業開始時に [.github/copilot-instructions.md](./.github/copilot-instructions.md) を読み、このリポジトリの共通指示として従う。そこで継続監視を指示されたskillは、正本の `description` も確認する。
- Codexとして動作している場合に限り、各セッションの開始時に、リポジトリルートで `python3 .codex/setup_codex_hooks.py --check`（Windowsでは `python`）を実行し、成功してから依頼された作業に着手する。失敗した場合は作業を止め、原因を報告する。未信頼の場合はhook定義の変更内容を確認してから `--check` を外してセットアップし、新しいセッションを開始するよう案内する。信頼情報を自動更新しない。
- このリポジトリのskillは [.agents/skills](./.agents/skills) から選び、作業に該当するskillの `SKILL.md` を読んで使う。
- 指示と実行手順の正本は [.github/copilot-instructions.md](./.github/copilot-instructions.md) と [.github/skills](./.github/skills)。[.agents/skills](./.agents/skills) はCodexが発見するためのラッパーとし、実行手順は正本を参照する。
- 共通指示や手順の変更は正本で行う。ラッパーの管理方法は、各skillが参照する共通規約に従う。
