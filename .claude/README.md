# .claude README

Claude Code向けの設定を置く。

|項目|役割|
|--|--|
|[skills](./skills)|[.github/skills](../.github/skills) のskillをClaude Codeが発見するためのラッパー。管理方法は [skillの共通規約](../.github/skills/create-skill/references/skill-conventions.md) を参照。|
|[settings.json](./settings.json)|[.github/hooks](../.github/hooks) のhookをClaude Codeで実行するための設定。以下で説明する。|

## hookの実行
### 背景
このリポジトリのhookは、Copilot SDKの形式（イベント名、入力、出力、トランスクリプト）で実装し、検証している。Claude Codeにもhookはあるが、形式が異なるため、同じスクリプトをそのまま登録しても動かない。

hookごとに互換処理を入れると、すべてのhookが2つの形式を意識することになる。そこで、hookの外側に置いた1本のアダプターがClaude Codeの形式をCopilot SDKの形式に変換し、既存のhookを変更せずに実行する。アダプターを1本にした理由と、Codexのアダプターと共通の実行・出力の集約は [hookランナーのREADME](../.github/hooks/helpers/runner/README.md#アダプターからの起動) を参照。ここではClaude Code固有の事項を記載する。

### 構成
|ファイル|役割|
|--|--|
|[settings.json](./settings.json)|対応するイベントごとに、起動スクリプトを1つだけ登録する。|
|[run_claude_hook.sh](../.github/hooks/helpers/runner/run_claude_hook.sh)|起動スクリプト。OSに合わせてPythonのコマンド名（Windowsでは `python`、macOS/Linuxでは `python3`）を選び、アダプターを起動する。Claude Codeのhook設定はOS別のコマンドを持てないため。|
|[run_claude_hook.py](../.github/hooks/helpers/runner/run_claude_hook.py)|アダプター。入力の `hook_event_name` から、実行するhookを決める。|
|[test_run_claude_hook.py](../.github/hooks/helpers/runner/test_run_claude_hook.py)|アダプター、起動スクリプト、`settings.json` のテスト。|

### 処理の流れ
1. Claude Codeの入力を、Copilot SDKの入力に変換する（[入力の変換](#入力の変換)）。
2. Stopでは、Claude CodeのトランスクリプトをCopilotのイベント履歴（`events.jsonl`）の形式に変換して一時フォルダーに書き、そのパスを `transcriptPath` として渡す（[トランスクリプトの変換](#トランスクリプトの変換)）。一時フォルダーはhookの実行後に削除する。
3. hook定義を読み、対象のhookを定義順に1つずつ実行して、出力をClaude Codeの形式の1つの出力にまとめる（[hookランナーのREADME](../.github/hooks/helpers/runner/README.md#共通の実行) を参照）。

### ランナーを通すかどうか
各hookをhookランナー（[run_hook.py](../.github/hooks/helpers/runner/run_hook.py)）経由で実行するかどうかは、`settings.json` ではなく、hook定義（`.github/hooks/<event-name>.json`・`.github/hooks/-repo-<event-name>.json`）の各要素の `bash` の書き方で決まる。ランナーを通さず直接起動にしたい場合は、hook定義を書き換えればよく、`settings.json` は変えない。判定はhookごとに行うため、同じファイル（例：`preToolUse.json`）の中で、あるhookはランナー経由、別のhookは直接起動、と書き分けてもよい。

|hook定義の `bash`|アダプターでの実行|起動・機能の記録|
|--|--|--|
|`python3 .github/hooks/helpers/runner/run_hook.py <実行スクリプト>`|ランナー経由で、アダプターのプロセス内で実行する。|あり|
|`python3 .github/hooks/helpers/events/<イベント名>/<hook名>/<hook名>.py`（`-repo-events` も同じ）|ランナーを通さず、[run_hook_script.py](../.github/hooks/helpers/runner/run_hook_script.py) でアダプターのプロセス内で実行する。|なし|
|それ以外（`block_commands.sh` など）|hook定義のコマンドのまま、子プロセスで実行する。|なし|

- 直接起動として扱うのは、`python3 ` の後に実行スクリプトのパスだけが続く場合に限る。`/usr/bin/python3` のようなフルパスや引数を付けると、子プロセスでの実行になる。
- Windowsでも、`powershell` ではなく `bash` の書き方で判定する。
- Copilotは、hook定義のコマンドをそのまま実行する。このため、同じ書き分けで、Copilotでも記録するかどうかが決まる。
- すべてのhookを直接起動、または `.sh` から起動する構成では、ランナーと記録用のutilityは不要になる。必要なファイルは [hookランナーのREADME](../.github/hooks/helpers/runner/README.md#記録せずに直接起動する) を参照。

例：一部のhookだけを使う別ソリューションで、`block_commands` と `load_copilot_instructions` だけを使う場合
- `settings.json` には、`PreToolUse` と `SessionStart` に、このリポジトリと同じ起動スクリプトのコマンドだけを登録する。`PreToolUse` には `"matcher": "Bash|PowerShell"` を付けて、関係ないツールではアダプターを起動しないようにしてもよい（matcherにはClaude Codeのツール名を書く）。
- `.github/hooks/preToolUse.json` には、`block_commands` の定義をこのリポジトリのまま書く（`.sh` から起動する）。
- `.github/hooks/sessionStart.json` には、`load_copilot_instructions` を直接起動の形（`python3 .github/hooks/helpers/events/sessionStart/load_copilot_instructions/load_copilot_instructions.py`）で書く。
- [test_run_claude_hook.py](../.github/hooks/helpers/runner/test_run_claude_hook.py) は `settings.json` がアダプターの対応する全イベントを登録していることを、[test_hook_configurations.py](../.github/hooks/tests/test_hook_configurations.py) はhook定義がランナー経由であることを検証する。持ち込む場合は、構成に合わせて期待値を変える。

### イベントの対応
|Claude Code|Copilot SDK|備考|
|--|--|--|
|`SessionStart`|`sessionStart`||
|`UserPromptSubmit`|`userPromptSubmitted`||
|`SubagentStart`|`userPromptSubmitted`|Copilotでは、サブエージェントへの依頼が `agentId` 付きのuserPromptSubmittedとして発火するため。依頼文（`prompt`）は空文字列になる。|
|`PreToolUse`|`preToolUse`||
|`PostToolUse`|`postToolUse`||
|`PostToolUseFailure`|`postToolUse` または `postToolUseFailure`|シェルの非ゼロ終了（エラーが `Exit code <終了コード>` で始まり、中断ではないもの）は `postToolUse`、それ以外は `postToolUseFailure`。Copilotでは、シェルの非ゼロ終了はツールの成功として扱われるため。|
|`Stop`|`agentStop`||

### 入力の変換
|Copilot SDK|Claude Code|
|--|--|
|`sessionId`|`session_id`|
|`timestamp`|アダプターの起動時刻（Unixミリ秒）|
|`cwd`|`cwd`|
|`agentId`|`agent_id`（サブエージェント内で発火したときだけある）|
|`source`|`source`|
|`prompt`|`prompt`|
|`toolName`|`tool_name` を下の表で変換した名前|
|`toolArgs`|`tool_input`（変換しない）|
|`toolResult.textResultForLlm`|`tool_response` に含まれる文字列を出現順に改行でつないだもの。シェルの非ゼロ終了では、エラーから `Exit code` の行を除いたもの。|
|`error`|`error`|
|`transcriptPath`|変換したトランスクリプトのパス（Stopだけ）|

`hook_event_name` は渡さない。[check_target_session](../.github/hooks/helpers/events/sessionStart/check_target_session/README.md) がこの項目でVS CodeのLocal harnessを検知するため。

|Claude Codeのツール|Copilotのツール|
|--|--|
|`Bash`|`bash`|
|`PowerShell`|`powershell`|
|`Edit`|`edit`|
|`Write`|`create`|
|`Read`|`view`|
|`Grep`|`grep`|
|`Glob`|`glob`|
|`WebFetch`|`web_fetch`|
|`Skill`|`skill`|

表にないツール（MCPのツール、`NotebookEdit` など）は名前を変えない。引数は変換しない。編集ツールの引数名の違い（`file_path`・`old_string`・`new_string`・`content`）は、[edit_tool_changes](../.github/hooks/helpers/utilities/edit_tool_changes/README.md) が元から受け付ける。

### トランスクリプトの変換
agentStopのhookは [read_transcript_events](../.github/hooks/helpers/utilities/read_transcript_events/read_transcript_events.py) でCopilotのイベント履歴を読む。Claude Codeのトランスクリプトから、hookが読むイベントを次のように組み立てる。サブエージェントのやり取り（`isSidechain`）は含めない。

|Copilotのイベント|Claude Codeの記録|
|--|--|
|`user.message`|ユーザーの文。hookの差し戻しなどの `isMeta` と、圧縮後の要約（`isCompactSummary`）は除く。|
|`assistant.message`|アシスタントの文（`text`）。入力の `last_assistant_message` が最後の文と異なる場合は、末尾に加える。Stopの時点で、最終応答がまだトランスクリプトに書き込まれていない場合があるため。|
|`tool.execution_start`|ツール呼び出し（`tool_use`）。ツール名は上の表で変換する。|
|`tool.execution_complete`|ツール結果（`tool_result`）。`success` はエラーでないこと。シェルは、成功なら終了コード0、エラーが `Exit code <終了コード>` で始まるなら成功扱いでその終了コードとする。|
|`hook.end` と `queued` の `user.message`|Stop hookの差し戻し（`hook_blocking_error`）。`---` の行で分け、hookごとの差し戻しに戻す。これで、各hookが「自分は差し戻し済みか」を判定できる。|
|`hook.start`|やり取りから補う（依頼の前に `userPromptSubmitted`、ツール呼び出しの前に `preToolUse`、結果の後に `postToolUse` または `postToolUseFailure`。hookやユーザーが拒否した呼び出し（`toolDenialKind`）の結果の後には補わない）。Claude Codeは出力のないhookの起動を記録しないため。末尾には今回の `agentStop` を加え、hookがトランスクリプトの追記を待たないようにする。|

### Copilotとの違いと制約
- Copilotは同じイベントのhookを並列に実行するが、アダプターは定義順に1つずつ実行する。
- プロセス内で実行するhookは、全体がClaude Codeのhookのタイムアウト（既定は600秒、UserPromptSubmitは30秒）に従う（[共通の制約](../.github/hooks/helpers/runner/README.md#共通の制約)）。タイムアウトすると、そのイベントのすべてのhookの出力が失われる。
- Stop hookの差し戻しは、ツール呼び出しを挟まずに8回続くとClaude Codeが打ち切る（`CLAUDE_CODE_STOP_HOOK_BLOCK_CAP` で変更できる）。
- `additionalContext` は、Claude Codeでは10,000文字が上限。
- Pythonがない環境では、アダプターの起動の失敗は非ブロックのエラーになるだけで、`check_python`・`block_commands` は働かない（[共通の制約](../.github/hooks/helpers/runner/README.md#共通の制約)）。Pythonが3.14より古い環境では、どちらも働く。
- `Edit` の `replace_all` は、編集後の内容の再現（`simulate_edit_tool_changes`）では最初の1か所だけの置換として扱われる。
- バックグラウンドで実行したシェル（`run_in_background`）は、終了コードを不明として扱う。
- 応答の途中でユーザーが送った文と、ローカルコマンド（`/compact` など）の記録は、新しい依頼として扱う。Copilotの `queued` のような区別を、Claude Codeの記録から確認できていないため。
- 拒否や助言の文言には、Copilotのツール名（`view`・`create` など）がそのまま出る。
- [debug_add_response_footer](../.github/hooks/helpers/events/agentStop/debug_add_response_footer/README.md) は、フッターの後の空行まで照合する。Claude Codeの最終応答は末尾の空行を持たないため、フッターが正しく付いても、上限の回数まで差し戻しが繰り返される。
- [load_copilot_instructions](../.github/hooks/helpers/events/sessionStart/load_copilot_instructions/README.md) が渡す指示は、[CLAUDE.md](../CLAUDE.md) が読むよう指示するものと同じ内容で、重複する。

### 対応していないイベント
次のCopilot SDKのイベントは変換しない。このイベントに登録したhookは、Claude Codeでは実行されない。該当するhookは [発動フロー](../.github/README.md#発動フロー) の表で、イベントごとに確認できる。

|Copilot SDK|理由|Claude Codeで働かない機能|
|--|--|--|
|`userPromptTransformed`|Claude Codeに相当するイベントがない。|デバッグモードでの、変換後のプロンプトの記録。|
|`permissionRequest`|Claude Codeにも `PermissionRequest` はあるが、変換しない。ツールの承認は、Claude Codeの権限設定（`settings.json` の `permissions`）で扱う。|読み取り専用のコマンドの自動承認。承認確認はClaude Codeの権限設定のとおりに出る。preToolUseの拒否はこれと関係なく働く。|

Claude Codeのイベントのうち、Copilotのhookと対応しうるのに登録しないものは次のとおり。

|Claude Code|理由|
|--|--|
|`SubagentStop`|Copilotでも、agentStopのhookはサブエージェントの停止を対象外としている。|
|`PermissionRequest`|上の表の `permissionRequest` のとおり。|

### 前提条件
- Git・Pythonの前提は [.github/README.md](../.github/README.md#前提条件) のとおり。
- 起動スクリプト（[run_claude_hook.sh](../.github/hooks/helpers/runner/run_claude_hook.sh)）の実行に `sh` が必要。Windowsでは、Git for Windowsに含まれるGit Bashの `sh` を使う。Claude Codeは、Git Bashがあればhookのコマンドをそこで実行する。リポジトリ全体でGitのインストールを前提とするのは、このため。
- クラウドのセッションでは、環境にPython 3.14以降を `python3` として用意する。3.14より古いと、`block_commands` がすべてのシェルの実行を拒否する。

### Windows用の `.cmd` を置かない理由
Copilotのhook定義は、1つのhookに `bash` と `powershell` のコマンドを併記できる。Claude Codeのhook設定は、1つのhookにコマンドを1つしか持てず、OSで出し分ける項目もない。

`.cmd` を呼ぶには `"shell": "powershell"` のhookを別に登録することになるが、PowerShellのないmacOS/Linuxでは、そのhookがイベントのたびにエラーになる（Claude Code 2.1.325で確認）。Git BashのないWindowsには対応しない。このリポジトリのhookはGitを必要とし、Git for WindowsにはGit Bashが含まれるため。

### 動作確認
Claude Code 2.1.325（Linux）で、実際のセッションを使って次を確認した。

- SessionStartで共通指示が渡り、UserPromptSubmitでデバッグモードが切り替わる。
- PreToolUseで、git管理下のファイルを書き換えるシェルコマンドが拒否され、理由がエージェントに届く。
- シェルの非ゼロ終了で、postToolUseのhookが実行される。
- SubagentStartで、サブエージェントに共通指示が渡る。
- Stopで差し戻しが届き、次のStopでは変換したトランスクリプトから差し戻し済みと判定される。

Windows、macOS、VS CodeのSession Target `Claude` では確認していない。

### 変更するとき
- hookの追加・削除・変更では、ここは変更しない。手順は [create-hook](../.github/skills/create-hook/SKILL.md)・[update-hook](../.github/skills/update-hook/SKILL.md) のとおり。
- 新しいイベントやツールに対応するときは、アダプターの対応表（`_EVENT_NAMES`・`_TOOL_NAMES`）、`settings.json`、テスト、このREADMEを更新する。
- Copilot SDKのイベントを使うhookを初めて追加したときは、そのイベントをアダプターで変換するかを決める。変換しない場合は、[対応していないイベント](#対応していないイベント) の表に加える。
