import io
import json
import os
import sqlite3
import sys
import time
from typing import cast

# hookの実行スクリプトをプロセス内で実行し（run_hook_script.py）、hookが起動・機能したかどうかを記録する。
_helpers_directory = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 本ディレクトリは、直接起動した場合はsys.path[0]として、アダプターから読み込まれた場合はアダプターが加えて探索先にある。
# ここで加えると、hookの実行中も探索先に残り、直接起動したhookと探索先が変わるため加えない。
from run_hook_script import resolve_hook_script as _resolve_hook_script, run_hook_script as _run_hook_script


def _get_session_id(hook_input_bytes):
    # 入力の検証は起動したhook自身が行うため、セッションIDを読めない入力では記録だけを行わない。
    # UUIDでない値も、状態の保存先を決められないため読めない入力とみなす。
    try:
        hook_input = json.loads(hook_input_bytes.decode('utf-8'))
    except ValueError:
        return None
    if not isinstance(hook_input, dict):
        return None
    session_id = hook_input.get('sessionId')
    sys.path.insert(0, os.path.join(_helpers_directory, 'utilities', 'get_state_path'))
    from get_state_path import parse_session_id
    try:
        parse_session_id(session_id)
    except ValueError:
        return None
    return session_id


def _is_fired(exit_code, output_bytes):
    # 終了コードが0以外か、空白や空のJSONオブジェクト以外を出力した場合を「機能した」とみなす。
    if exit_code != 0:
        return True
    output = output_bytes.decode('utf-8', errors='replace').strip()
    if not output:
        return False
    try:
        return json.loads(output) != {}
    except ValueError:
        return True


def main():
    # 型定義上の `sys.stderr` はreconfigureを持たないTextIOのため、静的型チェック向けに実体のTextIOWrapperとしてcastする。castは実行時に何もしない。
    cast(io.TextIOWrapper, sys.stderr).reconfigure(encoding='utf-8', errors='replace', newline='\n')

    if len(sys.argv) != 2:
        print('Usage: run_hook.py <repository-relative hook script path>', file=sys.stderr)
        return 2
    try:
        script_path, event_name, hook_name = _resolve_hook_script(sys.argv[1])
    except (ValueError, OSError) as ex:
        print(f'Failed to resolve hook script: {ex}', file=sys.stderr)
        return 2

    # 改行コードを変換せずに渡すため、標準入出力はバイト列のまま中継する。
    hook_input_bytes = sys.stdin.buffer.read()
    started_at_ms = time.time_ns() // 1_000_000
    exit_code, output_bytes, error_bytes = _run_hook_script(script_path, hook_input_bytes)

    sys.stdout.buffer.write(output_bytes)
    sys.stdout.buffer.flush()
    sys.stderr.flush()
    sys.stderr.buffer.write(error_bytes)
    sys.stderr.buffer.flush()

    # 記録に失敗してもhookの判定は変えず、終了コードはhookのものを返す。原因は標準エラーに出力する。
    try:
        session_id = _get_session_id(hook_input_bytes)
        if session_id is not None:
            sys.path.insert(0, os.path.join(_helpers_directory, 'utilities', 'hook_activity_state'))
            from hook_activity_state import record_hook_run
            record_hook_run(session_id, event_name, hook_name, started_at_ms, _is_fired(exit_code, output_bytes))
    # 記録に使うutilityを読み込めない場合（ImportError）も、記録の失敗として扱う。
    except (OSError, ValueError, ImportError, sqlite3.Error) as ex:
        print(f'Failed to record hook run for {hook_name}: {ex}', file=sys.stderr)
    return exit_code


if __name__ == '__main__':
    sys.exit(main())
