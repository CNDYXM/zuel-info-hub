"""版本号规范 X.Y.Z、满十进一与历史重排的可执行约束。"""
import re
from pathlib import Path

import app as web

ROOT = Path(__file__).resolve().parents[1]

# 重排前旧号 -> 现行新号；旧号仅作为迁移记录存在。
MAPPING = {
    "1.0.0": "1.0.0",
    "1.1.0": "1.0.1", "1.2.0": "1.0.2",
    "1.3.0": "1.1.0", "1.3.1": "1.1.1", "1.3.2": "1.1.2", "1.3.3": "1.1.3",
    "1.3.4": "1.1.4", "1.3.5": "1.1.5", "1.3.6": "1.1.6",
    "1.4.0": "1.2.0", "1.4.1": "1.2.1", "1.4.2": "1.2.2",
    "1.5.0": "1.3.0", "1.6.0": "1.3.1",
}
EXPECTED_CURRENT_ORDER = [
    "v1.3.3", "v1.3.2", "v1.3.1", "v1.3.0", "v1.2.2", "v1.2.1", "v1.2.0",
    "v1.1.6", "v1.1.5", "v1.1.4", "v1.1.3", "v1.1.2", "v1.1.1", "v1.1.0",
    "v1.0.2", "v1.0.1", "v1.0.0",
]


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def _tuple(version):
    return tuple(int(part) for part in version.lstrip("v").split("."))


def test_versioning_policy_states_x_user_owned_y_major_z_small_and_rollover():
    policy = _read("VERSIONING.md")
    readme = _read("README.md")
    for phrase in (
        "**X**", "**Y**", "**Z**", "由用户指定", "未经用户明确指定，智能体不得修改 `X`",
        "大功能的增加或移除", "UI/信息架构的大幅度改版", "技术路线或代码框架逻辑的重大变化",
        "上限为 **9**", "`Y + 1`、`Z = 0`", "Y 必须克制", "界限不明或主要是常规迭代时，默认归为 `Z + 1`",
    ):
        assert phrase in policy, phrase
    for phrase in ("## 版本号规则", "X 由用户指定", "Y 由智能体维护，必须克制", "Z 由智能体维护", "满十进一", "默认按 Z", "[VERSIONING.md](VERSIONING.md)"):
        assert phrase in readme, phrase
    assert "当前 `X = 1`" in policy and "未经用户明确指令，智能体不得修改 X" in readme


def test_historical_mapping_table_is_complete_and_y_is_restrained():
    policy = _read("VERSIONING.md")
    rows = re.findall(r"^\| `v([0-9.]+)` \| \*\*`v([0-9.]+)`\*\* \|", policy, re.M)
    assert dict(rows) == MAPPING and len(rows) == 15
    # 只有三次真正里程碑提升 Y：旧1.3.0→新1.1.0，旧1.4.0→新1.2.0，旧1.5.0→新1.3.0
    y_bumps = [old for old, new in MAPPING.items() if old != "1.0.0" and new.endswith(".0") and _tuple(new) > (1, 0, 0)]
    assert y_bumps == ["1.3.0", "1.4.0", "1.5.0"]
    assert max(_tuple(new)[1] for new in MAPPING.values()) == 3
    assert all(int(new.split(".")[2]) <= 9 for new in MAPPING.values())
    # 本次规则落地是在重排后的 v1.3.1 上增加一个小变更
    assert "| （重排基线） | **`v1.3.2`**" in policy and "| —（后续小改） | **`v1.3.3`**" in policy


def test_current_version_and_both_changelogs_follow_the_renumbered_history():
    assert web.APP_VERSION == "1.3.3"
    assert "- **版本**：v1.3.3" in _read("README.md")
    public = re.findall(r"^## (v[0-9.]+)", _read("CHANGELOG.md"), re.M)
    technical = re.findall(r"^## (v[0-9.]+)", _read("CHANGELOG.dev.md"), re.M)
    assert public == technical == EXPECTED_CURRENT_ORDER
    assert len(public) == 17 and len(set(public)) == 17
    assert all(int(v.split(".")[2]) <= 9 for v in public)
    assert public == sorted(public, key=_tuple, reverse=True)
    # 旧编号不再作为现行标题出现（仅允许在迁移说明的文字/对照表中出现）
    for retired in ("v1.4.0", "v1.4.1", "v1.4.2", "v1.5.0", "v1.6.0"):
        assert retired not in public and retired not in technical
    assert "版本编号重新梳理" in _read("CHANGELOG.md")
    assert "版本号规范落地与历史版本重排" in _read("CHANGELOG.dev.md")
