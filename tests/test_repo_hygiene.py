"""仓库层面的契约检查。

这些用例不启动 Home Assistant，只跑在纯文件上——所以 CI 里几秒就能跑完，
而它们挡掉的恰好是最容易漏、又最容易被 hassfest / HA 运行时挑出来的几类问题：

* manifest 键序（hassfest：domain、name 在前，其余字母序）
* strings.json 与 translations/en.json 漂移（改了英文文案忘了同步源文案）
* 翻译占位符和英文对不上（HA 启动时会刷 Validation of translation placeholders）
* hacs.json 声明了 zip_release 却没有 filename（HACS 会退回源码归档，下载数不动）
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
COMPONENT = ROOT / "custom_components" / "alienware"
TRANSLATIONS = COMPONENT / "translations"
PLACEHOLDER = re.compile(r"\{(\w+)\}")

MANIFEST = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))
HACS = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
DOMAIN = MANIFEST["domain"]


def test_manifest_key_order() -> None:
    """hassfest 要求 domain、name 在最前，其余键按字母序。"""
    keys = list(MANIFEST)
    assert keys[:2] == ["domain", "name"], f"前两个键必须是 domain/name，实际 {keys[:2]}"
    rest = keys[2:]
    assert rest == sorted(rest), f"domain/name 之后的键要按字母序：{rest}"


def test_manifest_domain_matches_directory() -> None:
    assert DOMAIN == COMPONENT.name


def test_strings_json_is_source_of_truth() -> None:
    """strings.json 是英文源文案，translations/en.json 必须与它一致。"""
    source = json.loads((COMPONENT / "strings.json").read_text(encoding="utf-8"))
    english = json.loads((TRANSLATIONS / "en.json").read_text(encoding="utf-8"))
    assert english == source, "translations/en.json 与 strings.json 不一致"


def _flatten(node, prefix=""):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _flatten(value, f"{prefix}.{key}" if prefix else key)
    elif isinstance(node, str):
        yield prefix, node


def _load(language: str) -> dict[str, str]:
    path = TRANSLATIONS / f"{language}.json"
    return dict(_flatten(json.loads(path.read_text(encoding="utf-8"))))


def _cases():
    english = _load("en")
    languages = sorted(p.stem for p in TRANSLATIONS.glob("*.json") if p.stem != "en")
    return [
        pytest.param(language, key, id=f"{language}:{key}")
        for language in languages
        for key in sorted(set(english) & set(_load(language)))
    ]


@pytest.mark.parametrize("language,key", _cases())
def test_placeholders_match_english(language: str, key: str) -> None:
    """每条译文用的占位符要和英文完全一致，顺序无关。"""
    expected = set(PLACEHOLDER.findall(_load("en")[key]))
    actual = set(PLACEHOLDER.findall(_load(language)[key]))
    assert actual == expected, (
        f"{language}.json {key}: 期望 {sorted(expected)}，实际 {sorted(actual)}"
    )


def test_zip_release_has_filename() -> None:
    if HACS.get("zip_release"):
        assert HACS.get("filename"), "zip_release: true 时必须给 filename"