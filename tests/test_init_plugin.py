import json

from specguard import init

pytest_plugins = ["pytester"]


def test_init_creates_and_is_idempotent(tmp_path):
    (tmp_path / "CLAUDE.md").write_text("# My project\n\nKeep this.\n")
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"allow": ["Bash(ls)"]}}))

    out = init.run(tmp_path, claude_code=True, precommit=True, ci=True)
    assert any("pyproject" in line for line in out)
    claude = (tmp_path / "CLAUDE.md").read_text()
    assert claude.startswith("# My project") and "Keep this." in claude
    assert "Never edit approved files" in claude and "specs/locked" in claude
    assert (tmp_path / "AGENTS.md").exists()
    settings = json.loads((tmp_path / ".claude" / "settings.json").read_text())
    assert settings["permissions"] == {"allow": ["Bash(ls)"]}
    cmds = [h["command"] for g in settings["hooks"]["PreToolUse"] + settings["hooks"]["PostToolUse"]
            for h in g["hooks"]]
    assert cmds == ["specguard hook pre-edit", "specguard hook post-edit"]
    assert (tmp_path / "specs" / "locked").is_dir()
    assert (tmp_path / ".pre-commit-config.yaml").exists()
    assert (tmp_path / ".github" / "workflows" / "specguard.yml").exists()

    init.run(tmp_path, claude_code=True, precommit=True, ci=True)  # second run changes nothing
    assert (tmp_path / "CLAUDE.md").read_text() == claude
    assert json.loads((tmp_path / ".claude" / "settings.json").read_text()) == settings
    assert (tmp_path / "pyproject.toml").read_text().count("[tool.specguard]") == 1


def test_pytest_plugin_runs_specs_and_runtime_checks(pytester):
    pytester.makepyprojecttoml('[tool.specguard]\nmodules = ["calc"]\n')
    pytester.makepyfile(calc='''
from specguard import spec, requires, ensures
@spec("C-1", intent="absolute value", examples=False)
@ensures(lambda result: result >= 0)
def absval(x: int) -> int:
    return x if x > -5 else -x
''', test_calc='''
import pytest
from specguard import PostconditionError
from calc import absval
def test_runtime_contract_fires():
    with pytest.raises(PostconditionError):
        absval(-1)
''')
    result = pytester.runpytest("-p", "no:cacheprovider")
    result.assert_outcomes(passed=1, failed=1)
    result.stdout.fnmatch_lines(["*specguard[[]C-1[]]*", "*@ensures failed*"])

    off = pytester.runpytest("--no-specguard", "-p", "no:cacheprovider")
    off.assert_outcomes(failed=1)  # no spec items, and runtime checks are off
