# approve_commands hook README

## 発動条件
permissionRequest（ツール `bash`・`powershell` の承認確認の前。preToolUseのhookがすべて拒否しなかった場合だけ発動する）

## 処理概要
定義ファイルの正規表現にコマンド全体が一致する読み取り専用のコマンドを承認し、ユーザーへの承認確認を省く。

## 処理詳細
1. 呼び出すツール（`toolName`）がbash・powershellの場合、オブジェクトの `toolInput` から `command` を取り出す。
2. 前後の空白を除いたコマンドが、`;`・`&`・`|`・`<`・`>`・`` ` ``・`$`・`(`・`)`・`{`・`}`・改行のいずれも含まず、[approved_command_definitions.json](./approved_command_definitions.json) のいずれかの正規表現に全体で一致した場合は、`{"behavior":"allow"}` を標準出力する。
3. それ以外の場合は `{}` を標準出力し、ユーザーへの確認を含む通常の承認フローに任せる。
4. 入力や定義ファイルを読めない場合も、原因を標準エラーに出力したうえで `{}` を標準出力し、終了コード0で終える。permissionRequestでは終了コード2が拒否になるため、他のhookと異なり異常終了しない。

## 承認するコマンド
正規表現の詳細は [approved_command_definitions.json](./approved_command_definitions.json) を参照。

|分類|承認するコマンド|承認しない例|
|---|---|---|
|ファイルの一覧・読み取り|`ls`・`pwd`・`cat`・`head`・`tail`・`wc`・`stat`・`du`・`df`・`which`|`file`（`-C` で書き込む）|
|テキスト検索|`grep`・`egrep`・`fgrep`・`rg`|`rg --pre`（任意のコマンドを実行する）|
|ファイル検索|`find`|`-exec`・`-execdir`・`-ok`・`-okdir`・`-delete`・`-fprint*`・`-fls` を含む `find`|
|gitの読み取り|`git` の `status`・`log`・`diff`・`show`・`blame`・`rev-parse`・`ls-files`・`shortlog`・`describe`、一覧表示だけの `branch`・`remote`（`-v`）|`--output`（ファイルに書き込む）・`--ext-diff`（外部コマンドを実行する）、ブランチ名を渡す `git branch`|
|PowerShellの読み取り|`Get-ChildItem`・`Get-Content`・`Get-Location`・`Get-Item`・`Select-String`・`Test-Path`・`Resolve-Path`|`Remove-Item` など|

gitの全体オプションは `--no-pager`・`--no-optional-locks`・`-C <フォルダー>` だけを許す。`-c` は設定（`core.fsmonitor`・`core.pager` など）で任意のコマンドを実行させられるため承認しない。

## 前提条件
- 公式の入出力仕様ではCopilot CLIだけが対象だが、VS CodeのCopilot Chatでも発動することを実機で確認した。クラウドエージェントでは承認確認がないため発動しない。
- Claude Code・CodexのアダプターはpermissionRequestを変換しないため、これらの実行環境では動かない。

## 制約と限界
- permissionRequestの入力形式は公式の入出力仕様に記載がない。`toolName`・`toolInput`（オブジェクト）・`sessionId`・`cwd`・`hookName`・`timestamp`・`permissionSuggestions` が渡されることを実機で確認した。
- preToolUseのhookが拒否したツール呼び出しにはpermissionRequestが発動しないことを実機で確認した。そのため、このhookが承認しても `block_*` の拒否は覆らない。
- 読み取り専用のコマンドでも、秘密情報を含むファイル（`~/.ssh` など）の読み取りは承認する。読み取り先のパスは区別しない。
- 括弧・`$` を含むコマンドは、bashでは安全なもの（`grep '(a|b)'` など）でも承認しない。
- 公式の入出力仕様では、サンドボックスの外に出るリクエスト（`requestSandboxBypass: true`）は、allowを返しても承認確認が出る。
