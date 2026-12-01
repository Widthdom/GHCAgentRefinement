import argparse
import os
import re
import sqlite3
import sys


# 複数のhookで共有する処理は、utilitiesのスクリプトから読み込む。
# hookのフォルダー → イベントのフォルダー → events → helpers の直下にutilitiesがある。
_utilities_directory = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), 'utilities',
)
sys.path[:0] = [
    os.path.join(_utilities_directory, 'read_hook_input'),
    os.path.join(_utilities_directory, 'write_hook_output'),
    os.path.join(_utilities_directory, 'truncate_text'),
    os.path.join(_utilities_directory, 'get_sha256_digest'),
    os.path.join(_utilities_directory, 'read_definitions'),
    os.path.join(_utilities_directory, 'get_state_path'),
    os.path.join(_utilities_directory, 'filter_first_time_denials'),
    os.path.join(_utilities_directory, 'get_display_path'),
    os.path.join(_utilities_directory, 'read_stored_file_content_for_write_comparison'),
    os.path.join(_utilities_directory, 'get_stripped_lines'),
]
import read_hook_input as _hook_input
import write_hook_output as _hook_output
from truncate_text import truncate_text as _truncate_text
from get_sha256_digest import get_path_sha256_digest as _get_path_sha256_digest
import read_definitions as _definitions
from get_state_path import get_state_path as _get_state_path
from filter_first_time_denials import filter_first_time_denials as _filter_first_time_denials
from get_display_path import get_display_path as _get_display_path
from read_stored_file_content_for_write_comparison import read_stored_file_content_for_write_comparison as _read_stored_file_content_for_write_comparison
from get_stripped_lines import get_stripped_lines as _get_stripped_lines


_EXCLUDED_FILE_PATTERNS_KEY = 'excludedFilePatterns'
# 判定の対象にする漢字の範囲。CJK統合漢字拡張A（U+3400〜U+4DBF）、CJK統合漢字（U+4E00〜U+9FFF）、
# CJK互換漢字（U+F900〜U+FAFF）、CJK統合漢字拡張B以降と互換漢字補助（U+20000〜U+3FFFF）。
_KANJI_PATTERN = re.compile('[㐀-䶿一-鿿豈-﫿\U00020000-\U0003FFFF]')
# この文字コードのどちらかで表せる漢字は、日本語フォントにグリフがあるものとみなす。
# CP932はIBM拡張漢字などを、JIS X 0213:2004は常用漢字の「𠮟」「塡」「剝」「頰」などを含む。
_JAPANESE_ENCODINGS = ('cp932', 'shift_jis_2004')
_MAX_CHARACTERS = 10
_MAX_SNIPPETS = 3
_MAX_SNIPPET_LENGTH = 80
_FINDING = '{file} would get {characters} ({snippets})'
_DENY_REASON = (
    'Edit denied: {findings}. These kanji are in neither CP932 nor JIS X 0213:2004, so Japanese fonts have no glyph '
    'for them and they are drawn with a Chinese font, which stands out in Japanese text. They are usually simplified '
    'or traditional Chinese characters mixed into Japanese. Rewrite them with the Japanese form of the character, or '
    'with the word Japanese uses. If Chinese text is intended, for example translation data, put it in a file whose '
    'path names the Chinese locale (such as zh-CN), or write the character by its code point, such as chr(0x8FD9) in '
    'Python. Retry this edit unchanged only if none of these is appropriate; this check denies it only once per file.'
)


def _load_definitions(path):
    label = 'non-Japanese kanji definitions'
    definitions = _definitions.read_definitions(path, label)
    return _definitions.get_regex_matchers(definitions, _EXCLUDED_FILE_PATTERNS_KEY, label, allow_empty_list=True)


def _is_japanese_kanji(character):
    for encoding in _JAPANESE_ENCODINGS:
        try:
            character.encode(encoding)
        except UnicodeEncodeError:
            continue
        return True
    return False


def _find_non_japanese_kanji(written, existing):
    # 戻り値は (該当する漢字のリスト, 該当行のリスト)。既存の内容に同じ行があるものは、元からあるものとみなす。
    existing_lines = _get_stripped_lines(existing)
    characters = []
    lines = []
    for line in written.splitlines():
        found = [
            character for character in _KANJI_PATTERN.findall(line)
            if not _is_japanese_kanji(character)
        ]
        trimmed = line.strip()
        if not found or trimmed in existing_lines:
            continue
        if trimmed not in lines:
            lines.append(trimmed)
        characters.extend(character for character in found if character not in characters)
    return characters, lines


def _format_characters(characters):
    formatted = ', '.join(f'"{character}" (U+{ord(character):04X})' for character in characters[:_MAX_CHARACTERS])
    if len(characters) > _MAX_CHARACTERS:
        formatted += f' and {len(characters) - _MAX_CHARACTERS} more'
    return f'kanji that Japanese fonts lack: {formatted}'


def _format_snippet(line):
    return f'"{_truncate_text(line, _MAX_SNIPPET_LENGTH)}"'


def main(arguments=None):
    _hook_output.configure_output_streams()

    # テスト用に定義ファイルを差し替えられるようにする。
    parser = argparse.ArgumentParser()
    parser.add_argument(
        '--definitions-path',
        default=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'non_japanese_kanji_definitions.json'),
    )
    parsed_arguments = parser.parse_args(arguments)

    try:
        excluded_file_patterns = _load_definitions(parsed_arguments.definitions_path)

        hook_input = _hook_input.read_hook_input()
        state_path = _get_state_path('block_non_japanese_kanji', hook_input.get('sessionId'))
        cwd = _hook_input.get_cwd(hook_input)
        tool_name, tool_args = _hook_input.get_tool_call(hook_input)

        real_cwd = os.path.realpath(cwd)
        candidates = []
        # 編集ツールの引数の解析は、共通utilityで行う。
        sys.path.insert(0, os.path.join(_utilities_directory, 'edit_tool_changes'))
        from edit_tool_changes import extract_edit_tool_changes
        for change in extract_edit_tool_changes(tool_name, tool_args):
            path = os.path.realpath(os.path.join(cwd, change['path']))
            display_path = _get_display_path(path, real_cwd)
            # パターンは、get_display_pathがOSによらず `/` 区切りで返すパスに対して照合する。
            if any(pattern.search(display_path) for pattern in excluded_file_patterns):
                continue
            current = (_read_stored_file_content_for_write_comparison(path) if os.path.isfile(path) else None) or ''
            characters, lines = _find_non_japanese_kanji(change['written'], '\n'.join([change['removed'], current]))
            if lines:
                # 状態にはパスを保存せず、照合用のSHA-256だけを保存する。
                file_key = _get_path_sha256_digest(path)
                candidates.append((file_key, _FINDING.format(
                    file=display_path, characters=_format_characters(characters),
                    snippets=', '.join(_format_snippet(line) for line in lines[:_MAX_SNIPPETS]),
                )))

        reasons = []
        if candidates:
            reasons = _filter_first_time_denials(state_path, candidates)
    except (OSError, UnicodeError, ValueError, ImportError, sqlite3.Error) as ex:
        print(f'Failed to check non-Japanese kanji: {ex}', file=sys.stderr)
        return 2

    if reasons:
        reason = _DENY_REASON.format(findings='; '.join(reasons))
        print(reason, file=sys.stderr)
        # 正常な拒否なので終了コードは0。
        _hook_output.write_deny_decision(reason)
    return 0


if __name__ == '__main__':
    sys.exit(main())
