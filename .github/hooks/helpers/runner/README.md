# hook runner README

## 役割
hook定義JSONから各hookの実行スクリプトを起動し、hookが実際に起動したかどうかと、機能したかどうかを記録する。

Copilotのトランスクリプトには、`hook.start` と `hook.end` がイベント種別（hookType）ごとに1組しか記録されない。どのhookが起動したか、どのhookが出力したかは区別されないため、本ランナーで記録する。

## 起動方法
JSONの `bash` には `python3 .github/hooks/helpers/runner/run_hook.py <実行スクリプト>`、`powershell` には `python .github/hooks/helpers/runner/run_hook.py <実行スクリプト>` を記述する。実行スクリプトは、リポジトリルートからの相対パスで `.github/hooks/helpers/events/<イベント名>/<hook名>/<hook名>.py` を指定する。このリポジトリ専用のhookは `.github/hooks/helpers/-repo-events/<イベント名>/<hook名>/<hook名>.py` を指定する。

## 処理詳細
1. 引数の実行スクリプトが `helpers/events/<イベント名>/<hook名>/<hook名>.py` または `helpers/-repo-events/<イベント名>/<hook名>/<hook名>.py` の形で存在するか確認する。違う場合は原因を標準エラーに出力し、終了コード2で終了する。
2. 実行スクリプトを、子プロセスにせずランナーのプロセス内で `runpy.run_path(..., run_name='__main__')` により実行する（[実行方式](#実行方式)を参照）。標準入力はバイト列のまま渡し、標準出力・標準エラーは差し替えたバッファで受け取る。
3. 受け取った標準出力・標準エラーをバイト列のまま中継し、hookの終了コードをそのまま返す。
4. 入力の `sessionId` がUUIDとして読める場合、起動時刻・イベント名・hook名・機能したかどうかを `<一時フォルダー>/ghc_agent_refinement/hook_states/hook_activity/<セッションID>.sqlite3` に記録する。記録は [hook_activity_state.py](../utilities/hook_activity_state/hook_activity_state.py) で読み書きする。

手順1・2（実行スクリプトの検証とプロセス内での実行）は [run_hook_script.py](./run_hook_script.py) にあり、本ランナー（[run_hook.py](./run_hook.py)）は手順3・4（中継と記録）を担う。アダプターは、記録しない直接起動のhookで run_hook_script.py だけを使う（[記録せずに直接起動する](#記録せずに直接起動する)）。

## 実行方式
### プロセス内で実行する理由
Copilotは `timeoutSec` を超えたhookのプロセスを終了させる。hookを子プロセスとして起動すると、終了させられるのはランナーだけで、子のhookは取り残されて最後まで動くことがある。このとき、Copilotはタイムアウトとして扱って出力を捨てるのに、hookの副作用（状態ファイルへの書き込みなど）だけが後から残る。たとえば `block-*` 系のhookは「同じファイルの拒否は1回だけ」という状態を記録するため、拒否がエージェントに届かないまま記録だけが残り、次の同じ編集が素通りする。

プロセス内で実行すれば、ランナーの終了とともにhookも止まり、ランナー導入前と同じタイムアウトの振る舞いになる。子プロセスを起動しないので、hookごとのPythonの起動も1回で済む。

### 直接起動との違いを埋める処理
直接 `python <実行スクリプト>` で起動した場合と同じに振る舞うよう、次のように再現する。
- `sys.stdin`・`sys.stdout`・`sys.stderr` を、元のストリームと同じエンコーディング・エラー処理・改行コード変換（Windowsでは変換し、それ以外では変換しない）のストリームに差し替える。hookが `reconfigure` してもよい。この設定は、hookが `reconfigure` する前の出力（読み込み時のエラーメッセージなど）に使われる。
- `sys.argv` を `[<実行スクリプト>]`、`sys.path[0]` を実行スクリプトのディレクトリにする。
- `sys.exit` の引数は、インタープリターと同じ規則で終了コードにする（`None` は0、整数はその値、それ以外は標準エラーに出力して1）。
- 捕捉されなかった例外は、トレースバックを標準エラーに出力して終了コード1にする。
- 実行後は差し替えたものを元に戻す。

### 採用しなかった案
|案|採用しなかった理由|
|--|--|
|子プロセスとして起動し、ランナー側で `subprocess.run(timeout=...)` により `timeoutSec` より先に止める|JSONの `timeoutSec` と同じ値をランナーの引数にも書く二重管理になる。`timeoutSec` を省略したhookでは、Copilotの既定のタイムアウトも知る必要がある。|
|子プロセスとして起動し、OSの機能で親の終了時に子も止める（WindowsのJob Object、LinuxのPR_SET_PDEATHSIG）|macOSに同等の仕組みがなく、OS固有の処理（ctypesなど）が増える。[共通規約](../../../skills/create-hook/references/hook-conventions.md)の「Windows、macOS、Linuxのすべてを対象にする」に合わない。|

## 機能したとみなす条件
- 終了コードが0以外。
- 標準出力が空・空白だけ・空のJSONオブジェクト（`{}`）のいずれでもない。

## 例外
- `sessionId` を読めない入力（UUIDとして解析できない値を含む）のときは、記録だけを行わない。入力の検証は起動したhook自身が行う。
- [check_python](../events/sessionStart/check_python/README.md) と [block_commands](../events/preToolUse/block_commands/README.md) は本ランナーを通さない。Pythonが無い環境や古い環境でも、Pythonの不足を報告したりコマンドを拒否したりする必要があるため。この2つは起動も機能も記録されない。

## 制約と限界
### プロセス内で実行する場合の制約
- hookが `os._exit` を呼ぶと、出力の中継と記録を行わずにランナーごと終了する。
- hookが起動した子プロセスが、出力をパイプで受け取らずに標準出力へ直接書くと、記録の判定から漏れる。今のhookのgit呼び出しは、どれも出力をパイプで受け取るか捨てている。
- タイムアウトで終了させられたhookは記録されない。

### 未確認の事項
Copilotはhookのコマンドを `bash`/`powershell` 経由で起動する。タイムアウト時にCopilotが終了させるのがシェルだけの場合、その先の `python` はランナーの方式によらず取り残される可能性がある。実際に `timeoutSec` を超えるhookでの確認は未実施。

## アダプターからの起動
Claude CodeとCodexでは、アダプターがホストの入出力をCopilot SDKの形式に変換し、hook定義のhookを本ランナーで実行する。起動と機能の記録は、Copilotからの起動と同じく行う。

|アダプター|担当|
|--|--|
|[run_claude_hook.py](./run_claude_hook.py)|Claude Codeの入力・トランスクリプトの変換。設定、変換の規則、Claude Code固有の制約は [.claude/README.md](../../../../.claude/README.md) を参照。|
|[run_codex_hook.py](./run_codex_hook.py)|Codexの入力・履歴の変換。設定、公式仕様への参照、Codex固有の制約は [.codex/README.md](../../../../.codex/README.md) を参照。|
|[adapted_hook_runtime.py](./adapted_hook_runtime.py)|両アダプターに共通の、hook定義の読み込み、順次実行、出力の集約、変換した履歴の末尾の補完（最終応答と `agentStop` の `hook.start`）と書き出し。以下で説明する。|

### アダプターを1本にする理由
hookごとにホスト向けのラッパーを作らず、イベントごとにアダプターを1つだけ登録する。理由は次のとおり。

- Claude CodeもCodexも、同じイベントのhookを並列に実行する。アダプターを1本にすれば、状態を共有するhookを定義順に1つずつ実行でき、拒否や差し戻しも1つにまとめて返せる。
- hookの一覧を `.github/hooks` のhook定義だけに書けば済み、ホストの設定（`.claude/settings.json`・`.codex/hooks.json`）と二重に管理せずに済む。hookを追加・削除しても、ホストの設定は変わらない。

### 共通の実行
1. 対応するイベントのhook定義を、このリポジトリ専用の定義（`-repo-<event-name>.json`）、共通の定義（`<event-name>.json`）の順に読む。`matcher` があるhookは、変換後のツール名の全体に一致するものだけを対象にする。
2. 対象のhookを定義順に1つずつ実行する。拒否や差し戻しを出力したhookがあっても、残りのhookを実行する。
   - 本ランナーを通すhookは、アダプターのプロセス内で本ランナーを呼び出して実行する。hookごとにPythonを起動しないため。
   - 実行スクリプトを直接起動するhook（`bash` が `python3 .github/hooks/helpers/events/...py` または `python3 .github/hooks/helpers/-repo-events/...py` だけのもの）は、本ランナーを通さず、アダプターのプロセス内で [run_hook_script.py](./run_hook_script.py) により実行する。起動と機能は記録しない（[記録せずに直接起動する](#記録せずに直接起動する)）。
   - それ以外のhook（`check_python`・`block_commands` など）は、hook定義のコマンド（Windowsでは `powershell`、それ以外では `bash`）のまま、リポジトリルートで子プロセスとして実行する。
   - 本ランナー（run_hook.py）は、本ランナーを通すhookがあるときにだけ読み込む。
3. 各hookの出力を、ホストの形式の1つの出力にまとめる（[出力の集約](#出力の集約)）。

### 出力の集約
|Copilot SDKの出力|ホストの出力|
|--|--|
|`permissionDecision: "deny"`（preToolUse）|`hookSpecificOutput.permissionDecision: "deny"`。複数のhookの理由は空行でつなぐ。|
|`decision: "block"`（agentStop）|`decision: "block"`。複数のhookの理由は `---` の行でつなぐ。アダプターは履歴の変換で同じ区切りで分け、hookごとの差し戻しに戻す。|
|`additionalContext`|`hookSpecificOutput.additionalContext`。複数のhookの助言は空行でつなぐ。Stopでは渡さない（ホストが応答を続行させるため）。|
|`systemMessage`|`systemMessage`。複数のhookの文は空行でつなぐ。|

終了コードは次のとおり。

- 出力があれば、出力して0で終える。
- 出力がなく、異常終了したhookがあれば、1で終える。Claude CodeでもCodexでも終了コード2が「ブロック」を意味し、hookの異常終了（入力の不正など）でツールの実行や応答の終了が止まるため、非ブロックのエラーである1にする。原因はhookが標準エラーに出力する。
- 異常終了したhookでも、判定のJSONを出力していれば判定を採用する。Pythonが古いときに [block_commands](../events/preToolUse/block_commands/README.md) がシェルの実行を拒否できるようにするため。

### 共通の制約
- hook定義の `timeoutSec` は、本ランナーを通さないhookにだけ適用する。プロセス内で実行するhookは個別に止められず、全体がホストのhookのタイムアウトに従う。
- アダプター自体がPythonで動くため、Pythonがない環境ではアダプターが起動できず、[check_python](../events/sessionStart/check_python/README.md) の案内も `block_commands` の拒否も働かない。

### 記録せずに直接起動する
hookの起動・機能の記録が不要な構成（このリポジトリを元にした別ソリューションで、一部のhookだけを使う場合など）では、hook定義の `bash` に `python3 <実行スクリプト>`、`powershell` に `python <実行スクリプト>` を記述し、本ランナーを通さず実行スクリプトを直接起動してよい。実行スクリプトの配置は本ランナーと同じ規則に従う。

- Copilotは実行スクリプトを直接起動する。
- アダプターは本ランナーを通さず、自身のプロセス内で実行する（[共通の実行](#共通の実行)）。実行スクリプトの検証とプロセス内での実行の方式は本ランナーと同じで、記録だけを行わない。検証に失敗した場合は原因を標準エラーに出力し、そのhookを終了コード2の異常終了として扱う。
- すべてのhookを直接起動（または `block_commands` のように `.sh`・`.cmd` から起動）する場合、本ランナー（run_hook.py）と記録用のutility（[hook_activity_state](../utilities/hook_activity_state/hook_activity_state.py)・[get_state_path](../utilities/get_state_path/get_state_path.py)）は不要になる。必要なファイルは、この節の末尾の表のとおり。
- 記録を読む [debug_add_response_footer](../events/agentStop/debug_add_response_footer/README.md) は、直接起動したhookを表示しない。
- このリポジトリのhook定義は、すべてのhookを記録するため本ランナーを通す（[test_hook_configurations.py](../../tests/test_hook_configurations.py) で検証する）。別ソリューションで直接起動の定義にする場合は、同じテストの期待値も合わせる。

本ランナーを使わない構成で必要なファイルは次のとおり。各hookが読み込むutilityは別に必要。

|アダプター|必要なファイル|
|--|--|
|共通|[adapted_hook_runtime.py](./adapted_hook_runtime.py)・[run_hook_script.py](./run_hook_script.py)|
|Claude Code|[run_claude_hook.sh](./run_claude_hook.sh)・[run_claude_hook.py](./run_claude_hook.py) と、run_claude_hook.py が読み込むutility（[collect_json_string_values](../utilities/collect_json_string_values/collect_json_string_values.py)・[parse_tool_calls](../utilities/parse_tool_calls/parse_tool_calls.py)）|
|Codex|[run_codex_hook.py](./run_codex_hook.py) と、run_codex_hook.py が読み込むutility（[collect_json_string_values](../utilities/collect_json_string_values/collect_json_string_values.py)）|

## 備考
- 記録に失敗しても、hookの出力と終了コードは変えない。失敗の原因は標準エラーに出力する。
- 記録を読むのは [debug_add_response_footer](../events/agentStop/debug_add_response_footer/README.md) のみ。
