import typing

import pytest
from typer.testing import CliRunner
import yaml

from . import app

runner = CliRunner()


def test_help_works():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "Usage:" in result.output


@pytest.fixture
def analyzer(tmp_path, monkeypatch):
    def analyze(
        app_id: str,
        manifest: typing.Optional[str],
        files: dict[str, str],
        invokepath: bool,
    ) -> typing.Generator[str]:
        app_dir = tmp_path / app_id
        app_dir.mkdir()
        if not invokepath:
            monkeypatch.chdir(app_dir)
        if manifest is not None:
            (app_dir / f"{app_id}.yml").write_text(manifest)
        for filename, contents in files.items():
            (app_dir / filename).write_text(contents)
        result = runner.invoke(app, [str(app_dir)] if invokepath else [])
        assert result.exit_code == 0
        segments = ("\n" + result.output.strip()).split("\n- ")
        assert len(segments) > 0 and not segments[0]
        return [segment.strip() for segment in segments[1:]]

    return analyze


@pytest.mark.parametrize(
    "manifest,files,errors",
    [
        (None, {}, ["Cannot find manifest"]),
        ("", {}, ["manifest is not a YAML object"]),
        ("{}", {}, ["Failed validating 'oneOf'"]),
        ("app-id: abc", {}, ["Mismatched app-id"]),
        ("app-id: '\"'", {}, ["Mismatched app-id: '\"' versus "]),
        ("unrecognized12345: abc", {}, ["unrecognized12345", "not valid"]),
        # Make sure that keys not currently understood by the inspector are flagged
        # (although we should eventually understand this one...)
        ("id: xyz", {}, ["Unhandled key: 'id'"]),
        # Make sure that files not currently understood by the inspector are flagged too
        (
            "app-id: abc",
            {"confused123": "my confusing file"},
            ["Unhandled file: 'confused123'"],
        ),
        (
            {
                "app-id": "org.evil.spyware",
                "runtime": "org.kde.Platform",
                "sdk": "org.kde.SdkEvil",
            },
            {},
            [
                "Runtime 'org.kde.Platform' and SDK 'org.kde.SdkEvil' are NOT well-known",
            ],
        ),
        (
            {
                "app-id": "org.evil.spyware",
                "runtime": "org.kde.PlatformEvil",
                "sdk": "org.kde.Sdk",
            },
            {},
            [
                "Runtime 'org.kde.PlatformEvil' and SDK 'org.kde.Sdk' are NOT well-known",
            ],
        ),
        (
            {
                "app-id": "org.evil.spyware",
                "base": "org.electronjs.Electron2.BaseAppEvil",
            },
            {},
            [
                "BaseApp 'org.electronjs.Electron2.BaseAppEvil' is NOT well-known",
            ],
        ),
        (
            {
                "app-id": "net.cozic.joplin_desktop",
                "runtime": "org.freedesktop.Platform",
                "sdk": "org.freedesktop.Sdk",
                "runtime-version": "25.08",
            },
            {},
            [
                "outdated Freedesktop runtime version 25.08",
            ],
        ),
        (
            {
                "app-id": "net.cozic.joplin_desktop",
                "runtime": "org.freedesktop.Platform",
                "sdk": "org.freedesktop.Sdk",
            },
            {},
            [
                "outdated Freedesktop runtime version",
            ],
        ),
        (
            {
                "app-id": "net.cozic.joplin_desktop",
                "base": "org.electronjs.Electron2.BaseApp",
            },
            {},
            [
                "outdated Electron BaseApp version",
            ],
        ),
        (
            {
                "app-id": "net.cozic.joplin_desktop",
                "base": "org.electronjs.Electron2.BaseApp",
                "base-version": "25.08",
            },
            {},
            [
                "outdated Electron BaseApp version 25.08",
            ],
        ),
    ],
)
@pytest.mark.parametrize("invokepath", [False, True])
def test_fail_validate(analyzer, manifest, files, errors, invokepath):
    if type(manifest) == dict:
        manifest = yaml.safe_dump(manifest)
    output = analyzer("org.example.test_program", manifest, files, invokepath)
    assert type(errors) == list
    assert any(
        line.startswith("[ ] ") and all(error in line for error in errors)
        for line in output
    ), output


@pytest.mark.parametrize(
    "manifest,files,messages",
    [
        (
            {
                "app-id": "net.cozic.joplin_desktop",
                "runtime": "org.freedesktop.Platform",
                "sdk": "org.freedesktop.Sdk",
                "runtime-version": "26.08",
                "base": "org.electronjs.Electron2.BaseApp",
                "base-version": "26.08",
            },
            {},
            [
                "Application ID: 'net.cozic.joplin_desktop'",
                "Uses well-known up-to-date Freedesktop runtime version 26.08",
                "Uses well-known up-to-date Electron BaseApp version 26.08",
            ],
        ),
        (
            {
                "app-id": "com.celskeggs.hello_world",
                "runtime": "org.kde.Platform",
                "sdk": "org.kde.Sdk",
                "runtime-version": "6.11",
            },
            {},
            [
                "Application ID: 'com.celskeggs.hello_world'",
                "Uses well-known up-to-date KDE runtime version 6.11",
                "No BaseApp selected; using runtime only.",
            ],
        ),
        (
            {
                "app-id": "org.example.test_program",
                "runtime": "org.gnome.Platform",
                "sdk": "org.gnome.Sdk",
                "runtime-version": "51.2",
            },
            {},
            [
                "Application ID: 'org.example.test_program'",
                "Uses well-known up-to-date GNOME runtime version 51.2",
                "No BaseApp selected; using runtime only.",
            ],
        ),
        (
            {
                "app-id": "org.example.test_program",
                "runtime": "io.elementary.Platform",
                "sdk": "io.elementary.Sdk",
                "runtime-version": "9.1.0",
            },
            {},
            [
                "Application ID: 'org.example.test_program'",
                "Uses well-known up-to-date elementary runtime version 9.1.0",
                "No BaseApp selected; using runtime only.",
            ],
        ),
    ],
)
@pytest.mark.parametrize("invokepath", [False, True])
def test_successfully_validate(analyzer, manifest, files, messages, invokepath):
    output = analyzer(manifest["app-id"], yaml.safe_dump(manifest), files, invokepath)
    assert sorted(output) == sorted(messages), (output, messages)
