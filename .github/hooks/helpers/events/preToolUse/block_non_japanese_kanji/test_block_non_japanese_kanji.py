import json
import os
import subprocess
import sys
import tempfile
import unittest
import uuid


_script_directory = os.path.dirname(os.path.abspath(__file__))
_hook_path = os.path.join(_script_directory, 'block_non_japanese_kanji.py')
_hooks_directory = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(_script_directory))))
sys.path.insert(0, os.path.join(_hooks_directory, 'tests', 'helpers'))
from hook_test_output import run_tests as _run_tests

from hook_entry import get_hook_entry as _get_hook_entry

# 日本語フォントにない漢字は、コードではコード値で書き、復号した字をコメントに記載する。
_ZHE = chr(0x8FD9)  # 簡体字の「这」
_MEN = chr(0x4EEC)  # 簡体字の「们」
_SHUO_SIMPLIFIED = chr(0x8BF4)  # 簡体字の「说」
_SHUO_TRADITIONAL = chr(0x8AAA)  # 繁体字の「說」
_EXTENSION_B = chr(0x20000)  # CJK統合漢字拡張Bの先頭の字
_CHINESE = f'{_ZHE}是{_SHUO_SIMPLIFIED}明'
_SHITSU = chr(0x20B9F)  # 「𠮟」（JIS X 0213にだけある常用漢字）
_TAKA = chr(0x9AD9)  # 「髙」（CP932のIBM拡張漢字にだけある字）
_VARIATION_SELECTOR = chr(0xE0100)  # 異体字セレクタ（IVS）


class BlockNonJapaneseKanjiTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='ghc_block_non_japanese_kanji_test_')
        self.addCleanup(temporary.cleanup)
        self.__root = os.path.realpath(temporary.name)
        self.__environment = os.environ.copy()
        self.__environment.update({'TMPDIR': self.__root, 'TEMP': self.__root, 'TMP': self.__root})
        self.__directory = os.path.join(self.__root, 'workspace')
        os.makedirs(self.__directory)
        self.__write_file('app.md', '# 説明\n本文\n')
        self.__new_session()

    def __write_file(self, path, content):
        full_path = os.path.join(self.__directory, path)
        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        with open(full_path, 'w', encoding='utf-8', newline='\n') as file:
            file.write(content)

    def __new_session(self):
        # テストごとに別セッションとし、拒否の記録を持ち越さない。
        self.__session_id = str(uuid.uuid4())

    def __run_hook(self, hook_input, *arguments):
        raw = hook_input if isinstance(hook_input, bytes) else json.dumps(hook_input).encode('utf-8')
        return subprocess.run(
            [sys.executable, _hook_path, *arguments], input=raw,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=self.__environment, timeout=10,
        )

    def __run_call(self, tool_call):
        return self.__run_hook({
            'sessionId': self.__session_id, 'cwd': self.__directory, 'toolName': tool_call['name'], 'toolArgs': tool_call['args'],
        })

    def __assert_allowed(self, result, message):
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''), message)

    def __assert_denied(self, result, expected_parts, message):
        self.assertEqual(result.returncode, 0, f'{message} {result.stderr!r}')
        self.assertFalse(result.stdout.startswith(b'\xef\xbb\xbf'), f'{message} stdout must not start with a BOM.')
        output = json.loads(result.stdout.decode('utf-8'))
        self.assertEqual(output['permissionDecision'], 'deny', message)
        self.assertEqual(result.stderr.decode('utf-8').strip(), output['permissionDecisionReason'], message)
        for part in expected_parts:
            self.assertIn(part, output['permissionDecisionReason'], message)
        return output['permissionDecisionReason']

    def test_configuration(self):
        entry = _get_hook_entry(_hook_path)
        self.assertEqual(entry['timeoutSec'], 10)
        for tool_name in ('edit', 'functions.create', 'insert', 'str_replace_editor', 'apply_patch'):
            self.assertRegex(tool_name, f'^(?:{entry["matcher"]})$')
        self.assertNotRegex('bash', f'^(?:{entry["matcher"]})$')

    def test_non_japanese_kanji_are_denied(self):
        cases = [
            ('a.md', f'{_ZHE}{_MEN}の説明\n', ['"这" (U+8FD9)', '"们" (U+4EEC)']),  # 「这」「们」
            ('a.py', f'# {_SHUO_SIMPLIFIED}明\n', ['(U+8BF4)']),
            ('a.txt', f'{_SHUO_TRADITIONAL}明\n', ['(U+8AAA)']),
            ('a.md', f'{_EXTENSION_B}\n', ['(U+20000)']),
        ]
        for path, content, expected in cases:
            with self.subTest(content=content.encode('unicode_escape')):
                self.__new_session()
                self.__assert_denied(
                    self.__run_call({'name': 'create', 'args': {'path': path, 'file_text': content}}),
                    [path, 'kanji that Japanese fonts lack', *expected, 'neither CP932 nor JIS X 0213:2004',
                     'zh-CN', 'chr(0x8FD9)', 'Retry this edit unchanged only if'], path,
                )

    def test_japanese_and_other_characters_are_allowed(self):
        cases = [
            '日本語の文章。漢字・ひらがな・カタカナ、ｶﾀｶﾅ。\n',
            # CP932外だがJIS X 0213にある常用漢字と、JIS X 0213外だがCP932にあるIBM拡張漢字。
            f'{_SHITSU}責、塡補、剝離、頰、{_TAKA}橋\n',
            # 簡体字と字形が一致し、日本語フォントにもある字。
            '机・叶・后\n',
            f'葛{_VARIATION_SELECTOR}飾\n',
            '한국어, emoji \U0001F600, dash —, wave 〜\n',  # 絵文字「😀」、「—」、「〜」
            'escape = "\\u8fd9 is written as an escape"\n',
            'value = chr(0x8FD9)\n',
        ]
        for content in cases:
            with self.subTest(content=content.encode('unicode_escape')):
                self.__assert_allowed(
                    self.__run_call({'name': 'create', 'args': {'path': 'a.md', 'file_text': content}}), content,
                )

    def test_tool_formats(self):
        bad = _CHINESE
        cases = [
            ('edit', {'path': 'app.md', 'old_str': '本文', 'new_str': bad}),
            ('functions.edit', json.dumps({'path': 'app.md', 'old_str': '本文', 'new_str': bad})),
            ('str_replace_editor', {'command': 'str_replace', 'path': 'app.md', 'old_str': '本文', 'new_str': bad}),
            ('apply_patch', f'*** Begin Patch\n*** Update File: app.md\n@@\n-本文\n+{bad}\n*** End Patch\n'),
            ('insert', {'path': 'app.md', 'insert_line': 1, 'new_str': f'{bad}\n'}),
        ]
        for tool_name, args in cases:
            with self.subTest(tool_name=tool_name):
                self.__new_session()
                self.__assert_denied(self.__run_call({'name': tool_name, 'args': args}), ['app.md', '(U+8FD9)'], tool_name)

    def test_existing_lines_are_allowed(self):
        line = f'引用：{_CHINESE}'
        self.__write_file('legacy.md', f'{line}\n本文\n')
        self.__assert_allowed(
            self.__run_call({'name': 'edit', 'args': {'path': 'legacy.md', 'old_str': '本文', 'new_str': '本文を更新'}}),
            'Kanji that the file already has must be allowed.',
        )
        self.__assert_allowed(
            self.__run_call({'name': 'edit', 'args': {'path': 'legacy.md', 'old_str': line, 'new_str': f'  {line}'}}),
            'Reindenting an existing line must be allowed.',
        )

    def test_ignored_calls(self):
        for tool_call in (
            {'name': 'apply_patch', 'args': '*** Begin Patch\n*** Delete File: app.md\n*** End Patch\n'},
            {'name': 'str_replace_editor', 'args': {'command': 'view', 'path': 'app.md'}},
            {'name': 'bash', 'args': {'command': f'echo "{_CHINESE}" > a.md'}},
        ):
            with self.subTest(tool_call=tool_call['name']):
                self.__assert_allowed(self.__run_call(tool_call), 'Deletions and non-writing tools must be ignored.')

    def test_chinese_locale_files_are_allowed(self):
        for path in (
            'locales/zh-CN.json', 'locales/zh_TW/messages.po', 'i18n/zh/strings.json', 'README.zh-Hans.md',
            'docs/zh/index.md', 'strings.zh.yaml',
        ):
            with self.subTest(path=path):
                self.__assert_allowed(
                    self.__run_call({'name': 'create', 'args': {'path': path, 'file_text': f'{_CHINESE}\n'}}), path,
                )
        for path in ('src/zhang.md', 'locales/ja.json', 'docs/zhuyin.md'):
            with self.subTest(path=path):
                self.__new_session()
                self.__assert_denied(
                    self.__run_call({'name': 'create', 'args': {'path': path, 'file_text': f'{_CHINESE}\n'}}), [path], path,
                )

    def test_excluded_files_are_configurable(self):
        definitions_path = os.path.join(self.__root, 'definitions.json')
        with open(definitions_path, 'w', encoding='utf-8', newline='\n') as file:
            json.dump({'excludedFilePatterns': ['(?i)^fixtures/']}, file)
        hook_input = {
            'sessionId': self.__session_id, 'cwd': self.__directory, 'toolName': 'create',
            'toolArgs': {'path': 'fixtures/chinese.txt', 'file_text': _CHINESE},
        }
        self.__assert_allowed(self.__run_hook(hook_input, '--definitions-path', definitions_path), 'excluded')
        hook_input['toolArgs']['path'] = 'src/zh-CN.txt'
        self.__assert_denied(self.__run_hook(hook_input, '--definitions-path', definitions_path), ['src/zh-CN.txt'], 'not excluded')

    def test_denies_only_once_per_file(self):
        call = {'name': 'create', 'args': {'path': 'a.md', 'file_text': f'{_CHINESE}\n'}}
        self.__assert_denied(self.__run_call(call), ['a.md'], 'first')
        self.__assert_allowed(self.__run_call(call), 'The same file must not be denied twice.')
        self.__assert_denied(
            self.__run_call({'name': 'create', 'args': {'path': 'b.md', 'file_text': f'{_CHINESE}\n'}}),
            ['b.md'], 'Another file must still be denied once.',
        )

    def test_patch_files_are_reported_together_and_snippets_are_limited(self):
        lines = ''.join(f'+line{index} {_CHINESE}\n' for index in range(5))
        result = self.__run_call({'name': 'apply_patch', 'args': (
            f'*** Begin Patch\n*** Add File: a.md\n{lines}'
            f'*** Add File: b.md\n+{_SHUO_TRADITIONAL}\n*** End Patch\n'
        )})
        reason = self.__assert_denied(result, ['a.md', 'b.md', 'line2 ', '(U+8AAA)'], 'patch')
        self.assertNotIn('line3 ', reason)

    def test_characters_are_limited(self):
        characters = ''.join(
            chr(code) for code in range(0x8FD9, 0x8FD9 + 40)
            if not chr(code).encode('cp932', 'ignore') and not chr(code).encode('shift_jis_2004', 'ignore')
        )
        self.assertGreater(len(characters), 10)
        reason = self.__assert_denied(
            self.__run_call({'name': 'create', 'args': {'path': 'a.md', 'file_text': f'{characters}\n'}}),
            [' more'], 'many characters',
        )
        self.assertEqual(reason.count(' (U+'), 10)

    def test_long_snippet_is_truncated(self):
        content = f'{_CHINESE}{"y" * 200}\n'
        reason = self.__assert_denied(
            self.__run_call({'name': 'create', 'args': {'path': 'a.md', 'file_text': content}}), ['...'], 'long',
        )
        self.assertNotIn('y' * 100, reason)

    def test_invalid_input(self):
        def encode(value):
            return json.dumps(value).encode('utf-8')

        call = {'toolName': 'edit', 'toolArgs': {}}
        for name, hook_input in [
            ('empty', b''),
            ('not json', b'{'),
            ('not object', b'[]'),
            ('no session', encode({'cwd': self.__directory, **call})),
            ('invalid session', encode({'sessionId': 'x', 'cwd': self.__directory, **call})),
            ('no cwd', encode({'sessionId': self.__session_id, **call})),
            ('relative cwd', encode({'sessionId': self.__session_id, 'cwd': 'relative', **call})),
            ('no tool args', encode({'sessionId': self.__session_id, 'cwd': self.__directory, 'toolName': 'edit'})),
            ('tool name not string', encode({'sessionId': self.__session_id, 'cwd': self.__directory, 'toolName': 1, 'toolArgs': {}})),
            ('no tool name', encode({'sessionId': self.__session_id, 'cwd': self.__directory, 'toolArgs': {}})),
            ('invalid utf-8', b'\xff'),
        ]:
            with self.subTest(name=name):
                result = self.__run_hook(hook_input)
                self.assertEqual(result.returncode, 2, name)
                self.assertEqual(result.stdout, b'', name)
                self.assertIn(b'Failed to check non-Japanese kanji:', result.stderr)

    def test_invalid_definitions(self):
        valid_input = {'sessionId': self.__session_id, 'cwd': self.__directory, 'toolName': 'edit', 'toolArgs': {}}
        for name, content in [
            ('missing file', None),
            ('not json', '{'),
            ('not object', '[]'),
            ('missing excluded patterns', {}),
            ('empty excluded pattern', {'excludedFilePatterns': ['']}),
            ('invalid excluded regex', {'excludedFilePatterns': ['(']}),
        ]:
            with self.subTest(name=name):
                path = os.path.join(self.__root, f'definitions-{name.replace(" ", "-")}.json')
                if content is not None:
                    with open(path, 'w', encoding='utf-8', newline='\n') as file:
                        file.write(content if isinstance(content, str) else json.dumps(content))
                result = self.__run_hook(valid_input, '--definitions-path', path)
                self.assertEqual(result.returncode, 2, name)
                self.assertEqual(result.stdout, b'', name)
                self.assertIn(b'Failed to check non-Japanese kanji:', result.stderr)


if __name__ == '__main__':
    _run_tests()
