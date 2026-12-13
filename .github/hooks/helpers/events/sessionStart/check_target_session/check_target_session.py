import json
import os
import sys


# 複数のhookで共有する処理は、utilitiesのスクリプトから読み込む。
# hookのフォルダー → イベントのフォルダー → events → helpers の直下にutilitiesがある。
_utilities_directory = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), 'utilities',
)
sys.path[:0] = [
    os.path.join(_utilities_directory, 'read_hook_input'),
    os.path.join(_utilities_directory, 'write_hook_output'),
]
import read_hook_input as _hook_input
import write_hook_output as _hook_output

# ユーザーに表示する案内。
_SYSTEM_MESSAGE = (
    "This session is using the VS Code Local harness. Open the Agents window, create a new session, "
    "and select Copilot as the Session Target to use this repository's Copilot CLI-compatible hooks. "
    "Continue this task in that new session."
)
# エージェントに渡す案内。ユーザーが警告を見落としても、エージェントが応答で伝えるようにする。
_ADDITIONAL_CONTEXT = (
    "This session is running in the VS Code Local harness, where this repository's Copilot CLI-compatible hooks "
    "do not work correctly and hook errors can block tool calls. In your first response, before doing any work, "
    "tell the user to open the Agents window, create a new session with Copilot selected as the Session Target, "
    "and continue the task in that new session."
)


def main():
    _hook_output.configure_output_streams()

    # sessionStartのタイミングで本スクリプトの呼び出し元であるCopilotがPythonプロセスを起動し
    # 標準入力パイプにセッションIDや起動の種類を含むイベント情報をJSON形式で書き込むので、それを読み込む。
    # このように呼び出し元が渡してくるデータのことをpayloadと呼ぶ。
    #   空、JSONとして解析できない、JSONオブジェクト（最外側が{}）でない入力は異常終了。
    try:
        hook_input = _hook_input.read_hook_input()
    except (OSError, UnicodeError, ValueError) as ex:
        print(f'Failed to parse sessionStart hook input: {ex}', file=sys.stderr)
        return 2

    hook_event_name = hook_input.get('hook_event_name')

    # Copilot CLI / SDK ではこのキーがない想定なので、None の場合は何も出力せず正常終了する。
    if hook_event_name is None:
        return 0

    # VS Code Local harness の payload のイベント名は先頭が大文字の 'SessionStart' で、hook 設定の 'sessionStart' とは表記が異なる。
    # Python の文字列比較は大文字小文字を区別するため、この値に完全一致する場合だけ案内を出力する。
    if hook_event_name != 'SessionStart':
        return 0

    # JSONを構築して標準出力する。
    # VS Code Local harness は、systemMessage をユーザーへの警告として表示するだけで、エージェントには渡さない。
    # エージェントに渡るのは hookSpecificOutput.additionalContext だけのため、同じ案内を両方に出力する。
    # 出力はLocal harnessだけが受け取るため、Copilot SDKの形式（write_hook_output）ではなくLocal harnessの形式で書く。
    # separators=(',', ':')：項目間やキーと値の間に余分な空白を入れない。（出力をコンパクトにするための指定で、省略してもJSONとしては正しく伝わる。）
    # 引用符・バックスラッシュ・改行など、JSONとして必要なエスケープは、ensure_asciiの指定によらずjson.dumpsが常に行う。
    print(json.dumps({
        'systemMessage': _SYSTEM_MESSAGE,
        'hookSpecificOutput': {
            'hookEventName': 'SessionStart',
            'additionalContext': _ADDITIONAL_CONTEXT,
        },
    }, ensure_ascii=False, separators=(',', ':')))
    return 0


if __name__ == '__main__':
    sys.exit(main())
