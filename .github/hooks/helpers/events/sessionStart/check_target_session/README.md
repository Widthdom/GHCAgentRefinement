# check_target_session hook README

## 発動条件
sessionStart（セッション開始時）

## 処理概要
VS CodeのLocal harnessから起動されたセッションで、Session Targetを `Copilot` に切り替えるよう案内する。

## 処理詳細
入力の `hook_event_name` の有無と表記で起動元のharnessを判別し、VS CodeのLocal harnessの場合だけ、Session Targetを `Copilot` にして新しいセッションで作業するよう案内する。

案内は次の2つに出力する。Local harnessは `systemMessage` をユーザーへの警告として表示するだけでエージェントには渡さないため、ユーザーが警告を見落としてもエージェントが応答で伝えられるよう、`additionalContext` にも出力する。

|出力|宛先|内容|
|---|---|---|
|`systemMessage`|ユーザー（警告として表示）|Session Targetを `Copilot` にした新しいセッションで作業するよう案内する。|
|`hookSpecificOutput.additionalContext`（`hookEventName` は `SessionStart`）|エージェント|Local harnessではhookが正しく動かないことを伝え、作業の前に最初の応答で上の案内をユーザーに伝えるよう指示する。|

出力はLocal harnessだけが受け取るため、Copilot SDKの形式ではなく、Local harnessが読み取る形式（`hookSpecificOutput`）で書く。Local harnessは、`hookEventName` が実行中のイベントと一致しない `hookSpecificOutput` を捨てる。

|`hook_event_name`|起動元|動作|
|---|---|---|
|`SessionStart`（先頭大文字）|VS CodeのLocal harness|案内を出力する|
|なし|Copilot CLI・SDK|何も出力しない|
|上記以外（`sessionStart` など）|想定外|何も出力しない|

VS CodeのLocal harnessは、hook定義のイベント名 `sessionStart` とは異なり、先頭大文字の `SessionStart` を渡す。大文字小文字を区別して比較するため、`sessionStart` は一致しない。
