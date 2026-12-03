import json
import os
import re
import sys


# 複数のhookで共有する処理は、utilitiesのスクリプトから読み込む。
# hookのフォルダー → イベントのフォルダー → events → helpers の直下にutilitiesがある。
_utilities_directory = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), 'utilities',
)
sys.path[:0] = [
    os.path.join(_utilities_directory, 'write_hook_output'),
    os.path.join(_utilities_directory, 'read_definitions'),
    os.path.join(_utilities_directory, 'parse_tool_calls'),
]
import write_hook_output as _hook_output
import read_definitions as _definitions
import parse_tool_calls as _tool_calls


_DEFINITIONS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'approved_command_definitions.json')
# 区切り・連結・置換・リダイレクト・グループ・改行を含むコマンドは、全体が定義に一致しても承認しない。
#   - `;`・`&`・`|`・改行：安全なコマンドの後ろに別のコマンドをつなげて承認させない。
#   - `` ` ``・`$`：コマンド置換・変数展開で別のコマンドを実行させない。
#   - `<`・`>`：リダイレクトでファイルに書き込ませない。プロセス置換 `<(...)` も含む。
#   - `(`・`)`・`{`・`}`：PowerShellが括弧の中のコマンドやスクリプトブロックを引数として評価するため。
_COMPOUND_PATTERN = re.compile(r'[;&|<>`$(){}\r\n]')


def _get_command(hook_input):
    # permissionRequestには、ツールの引数がオブジェクトの `toolInput` として渡される（公式の入出力仕様に記載がないため実機で確認）。
    #   {"toolName": "bash", "toolInput": {"command": "git --no-pager status"}, ...}
    # `command` が文字列でなければNoneを返す。
    tool_input = hook_input.get('toolInput')
    if isinstance(tool_input, dict) and isinstance(tool_input.get('command'), str):
        return tool_input['command']
    return None


def _load_patterns():
    label = 'approved command definitions'
    definitions = _definitions.read_definitions(_DEFINITIONS_PATH, label, list)
    return [pattern for _, pattern in _definitions.build_named_regex_matchers(definitions, label)]


def _is_approved():
    hook_input = json.loads(sys.stdin.buffer.read().decode('utf-8'))
    if not isinstance(hook_input, dict):
        raise ValueError('hook input must be a JSON object.')
    tool_name = hook_input.get('toolName')
    if not isinstance(tool_name, str) or not _tool_calls.is_shell_tool(tool_name):
        return False
    command = _get_command(hook_input)
    if command is None:
        return False
    command = command.strip()
    if not command or _COMPOUND_PATTERN.search(command):
        return False
    return any(pattern.fullmatch(command) for pattern in _load_patterns())


def main():
    _hook_output.configure_output_streams()
    # 承認しない場合と異常の場合は `{}` を返し、ユーザーへの確認を含む通常の承認フローに任せる。
    # permissionRequestでは終了コード2が拒否になるため、異常でも終了コード0で終える。
    try:
        approved = _is_approved()
    except (OSError, UnicodeError, ValueError) as ex:
        print(f'approve_commands fell through to the normal permission flow: {ex}', file=sys.stderr)
        approved = False
    if approved:
        _hook_output.write_allow_behavior()
    else:
        print('{}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
