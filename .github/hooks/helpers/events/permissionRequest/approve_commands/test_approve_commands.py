import json
import os
import subprocess
import sys
import unittest

_script_directory = os.path.dirname(os.path.abspath(__file__))
_hook_path = os.path.join(_script_directory, 'approve_commands.py')
_hooks_directory = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(_script_directory))))
sys.path.insert(0, os.path.join(_hooks_directory, 'tests', 'helpers'))
from hook_test_output import run_tests as _run_tests
from hook_entry import get_hook_entry as _get_hook_entry

_APPROVED = {'behavior': 'allow'}
_FALL_THROUGH = {}


def _run(input_text):
    return subprocess.run(
        [sys.executable, _hook_path],
        input=input_text.encode('utf-8'),
        capture_output=True,
        check=False,
        timeout=30,
    )


def _run_command(command, tool_name='bash'):
    return _run(json.dumps({'toolName': tool_name, 'toolInput': {'command': command}}))


class ApproveCommandsTests(unittest.TestCase):
    def __assert_decisions(self, cases, tool_name='bash'):
        for command, expected in cases:
            with self.subTest(command=command):
                result = _run_command(command, tool_name)
                self.assertEqual((result.returncode, json.loads(result.stdout)), (0, expected))

    def test_file_listing_and_reading(self):
        self.__assert_decisions([
            ('ls', _APPROVED),
            ('ls -la src', _APPROVED),
            ('pwd', _APPROVED),
            ('cat README.md', _APPROVED),
            ('cat "path with space/a.txt"', _APPROVED),
            ('head -n 20 a.py', _APPROVED),
            ('tail -n 5 a.log', _APPROVED),
            ('wc -l a.py b.py', _APPROVED),
            ('  stat a.py  ', _APPROVED),
            ('which python3', _APPROVED),
            ('lsof', _FALL_THROUGH),
            ('catalog a', _FALL_THROUGH),
            ('file a.py', _FALL_THROUGH),
        ])

    def test_text_search(self):
        self.__assert_decisions([
            ('grep -rn "def main" .github', _APPROVED),
            ("rg -n 'pattern' src", _APPROVED),
            ('rg --pre-glob "*.gz" x', _APPROVED),
            # `--pre` は検索前に任意のコマンドを実行する。
            ('rg --pre ./script x', _FALL_THROUGH),
            ('rg --pre=./script x', _FALL_THROUGH),
        ])

    def test_find_without_actions(self):
        self.__assert_decisions([
            ('find . -name "*.py"', _APPROVED),
            ('find . -type f -newer a.py', _APPROVED),
            ('find . -name "*.pyc" -delete', _FALL_THROUGH),
            ('find . -exec rm x +', _FALL_THROUGH),
            ('find . -execdir rm x +', _FALL_THROUGH),
            ('find . -ok rm x +', _FALL_THROUGH),
            ('find . -fprint out.txt', _FALL_THROUGH),
            ('find . -fls out.txt', _FALL_THROUGH),
        ])

    def test_git_read_only(self):
        self.__assert_decisions([
            ('git status', _APPROVED),
            ('git --no-pager status --porcelain=v2', _APPROVED),
            ('git -C "repo path" --no-pager log --oneline -n 10', _APPROVED),
            ('git diff --stat main', _APPROVED),
            ('git show HEAD~1:README.md', _APPROVED),
            ('git blame -L 10,20 a.py', _APPROVED),
            ('git rev-parse --show-toplevel', _APPROVED),
            ('git ls-files', _APPROVED),
            ('git branch', _APPROVED),
            ('git branch -a -vv', _APPROVED),
            ('git branch --show-current', _APPROVED),
            ('git remote -v', _APPROVED),
            # 書き込み・外部コマンドの実行・設定の上書きを伴うもの。
            ('git diff --output=out.patch', _FALL_THROUGH),
            ('git log --output out.txt', _FALL_THROUGH),
            ('git diff --ext-diff', _FALL_THROUGH),
            ('git -c core.pager=x log', _FALL_THROUGH),
            ('git branch new-branch', _FALL_THROUGH),
            ('git branch -d old-branch', _FALL_THROUGH),
            ('git remote add origin x', _FALL_THROUGH),
            ('git commit -m x', _FALL_THROUGH),
            ('git checkout main', _FALL_THROUGH),
            ('git statuses', _FALL_THROUGH),
            ('git -C status', _FALL_THROUGH),
        ])

    def test_powershell_read_only_cmdlets(self):
        self.__assert_decisions([
            ('Get-ChildItem -Recurse src', _APPROVED),
            ('get-content README.md', _APPROVED),
            ("Select-String -Pattern 'x' -Path a.py", _APPROVED),
            ('Test-Path a.py', _APPROVED),
            ('Remove-Item a.py', _FALL_THROUGH),
            # 括弧の中のコマンドは引数として評価される。
            ('Get-Content (Remove-Item a.py)', _FALL_THROUGH),
            ('Get-ChildItem | ForEach-Object { Remove-Item $_ }', _FALL_THROUGH),
        ], tool_name='functions.powershell')

    def test_falls_through_for_compound_commands(self):
        self.__assert_decisions([
            ('git status; rm -rf x', _FALL_THROUGH),
            ('git status && rm -rf x', _FALL_THROUGH),
            ('cat a.py | sh', _FALL_THROUGH),
            ('cat a.py > b.py', _FALL_THROUGH),
            ('cat < a.py', _FALL_THROUGH),
            ('ls $(rm x)', _FALL_THROUGH),
            ('ls `rm x`', _FALL_THROUGH),
            ('ls $HOME', _FALL_THROUGH),
            ('ls &', _FALL_THROUGH),
            ('ls\nrm x', _FALL_THROUGH),
        ])

    def test_handles_long_unmatched_input_quickly(self):
        # 閉じていない引用符で照合が失敗しても、バックトラックで止まらない。
        result = _run_command('cat ' + 'a' * 5000 + '"')
        self.assertEqual(json.loads(result.stdout), _FALL_THROUGH)

    def test_falls_through_for_other_tools_and_missing_command(self):
        for hook_input in (
            {'toolName': 'edit', 'toolInput': {'command': 'ls'}},
            {'toolName': 'bash', 'toolInput': {}},
            {'toolName': 'bash'},
            {'toolName': 'bash', 'toolInput': json.dumps({'command': 'ls'})},
            {'toolName': 'bash', 'toolArgs': {'command': 'ls'}},
            {'toolInput': {'command': 'ls'}},
            {'toolName': 'bash', 'toolInput': {'command': '   '}},
        ):
            with self.subTest(hook_input=hook_input):
                result = _run(json.dumps(hook_input))
                self.assertEqual((result.returncode, json.loads(result.stdout)), (0, _FALL_THROUGH))

    def test_falls_through_with_exit_code_zero_for_invalid_input(self):
        # permissionRequestでは終了コード2が拒否になるため、不正な入力でも通常の承認フローに任せる。
        for input_text in ('', 'not json', '[]'):
            with self.subTest(input_text=input_text):
                result = _run(input_text)
                self.assertEqual((result.returncode, json.loads(result.stdout)), (0, _FALL_THROUGH))
                self.assertIn('approve_commands fell through', result.stderr.decode('utf-8'))

    def test_hook_entry(self):
        entry = _get_hook_entry(_hook_path)
        self.assertEqual((entry['matcher'], entry['timeoutSec']), ('(?:functions\\.)?(?:bash|powershell)', 10))


if __name__ == '__main__':
    _run_tests()
