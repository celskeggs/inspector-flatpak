import typing

import pytest
from typer.testing import CliRunner

from . import app

runner = CliRunner()


def test_help_works():
	result = runner.invoke(app, ["--help"])
	assert result.exit_code == 0
	assert "Usage:" in result.output


@pytest.fixture
def analyzer(tmp_path, monkeypatch):
	def analyze(manifest: typing.Optional[str]) -> typing.Generator[str]:
		monkeypatch.chdir(tmp_path)
		if manifest is not None:
			(tmp_path / f"{tmp_path.name}.yml").write_text(manifest)
		result = runner.invoke(app)
		assert result.exit_code == 0
		segments = ("\n" + result.output).split("\n-> ")
		assert len(segments) > 0 and not segments[0]
		return [segment[len("\n-> "):] for segment in segments]
	return analyze


def test_fail_empty(tmp_path, analyzer):
	output = analyzer(None)
	assert any(f"No such file or directory: '{tmp_path / tmp_path.name}.yml'" in line for line in output)


def test_fail_unrecognized(analyzer):
	output = analyzer("unrecognized12345: abc")
	assert any(f"unrecognized12345" in line and "not valid" in line for line in output)


# def test_fail_empty(tmp_path, monkeypatch):
