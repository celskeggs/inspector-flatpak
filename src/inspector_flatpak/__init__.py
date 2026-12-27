import dataclasses
import functools
import importlib.resources
import json
import pathlib
import typing

import jsonschema
import yaml
import typer

from . import schema

app = typer.Typer()


@dataclasses.dataclass
class FlatpakRuntime:
    name: str
    runtime: str
    sdk: str
    version: str


# From https://github.com/flatpak/flatpak-docs/blob/5a6b0c1df0921e503b75b2f6e4bdf335404c0989/docs/available-runtimes.rst
WELL_KNOWN_RUNTIMES = [
    # Version from https://freedesktop-sdk.gitlab.io/documentation/wiki/Releases.html - FIXME: Needs to be auto-updated!
    FlatpakRuntime(
        "Freedesktop", "org.freedesktop.Platform", "org.freedesktop.Sdk", "26.08"
    ),
    # Version from https://release.gnome.org/calendar/ - FIXME: Needs to be auto-updated!
    FlatpakRuntime("GNOME", "org.gnome.Platform", "org.gnome.Sdk", "51.2"),
    # Version from https://invent.kde.org/packaging/flatpak-kde-runtime/ default branch name - FIXME: Needs to be auto-updated!
    FlatpakRuntime("KDE", "org.kde.Platform", "org.kde.Sdk", "6.11"),
    # Version from https://github.com/elementary/flatpak-platform/releases - FIXME: Needs to be auto-updated!
    FlatpakRuntime(
        "elementary", "io.elementary.Platform", "io.elementary.Sdk", "9.1.0"
    ),
]


@dataclasses.dataclass
class FlatpakBaseApp:
    name: str
    package: str
    version: str


WELL_KNOWN_BASEAPPS = [
    # From https://docs.flatpak.org/en/latest/electron.html
    # Version based on default branch -- FIXME: Auto-update!
    FlatpakBaseApp("Electron", "org.electronjs.Electron2.BaseApp", "26.08"),
]


class FolderDecomposer:
    def __init__(self, folder: pathlib.Path):
        self.folder = folder
        self.observed = set()

    def observe(self, filename: str) -> typing.Optional[pathlib.Path]:
        filepath = self.folder / filename
        if filepath.exists():
            self.observed.add(filepath)
            return filepath
        return None

    def unobserved(self) -> list[pathlib.Path]:
        return [path for path in self.folder.iterdir() if path not in self.observed]


class ManifestDecomposer:
    def __init__(self, manifest: dict[str, typing.Any]):
        self.manifest = manifest
        self.observed = set()

    def observe(self, key: str, default: typing.Any = None) -> typing.Any:
        self.observed.add(key)
        return self.manifest.get(key, default)

    def unobserved(self) -> list[str]:
        return [key for key in self.manifest.keys() if key not in self.observed]


@dataclasses.dataclass
class Remark:
    message: str
    action_needed: bool

    @staticmethod
    def todo(message) -> Remark:
        return Remark(str(message), True)

    @staticmethod
    def note(message) -> Remark:
        return Remark(str(message), False)


class Flatpak:
    def __init__(self, folder: pathlib.Path):
        self.folder = folder.resolve()

    @staticmethod
    @functools.cache
    def schema() -> jsonschema.validators.Validator:
        schema_json = json.loads(
            importlib.resources.read_text(schema, "flatpak-manifest.schema.json")
        )
        return jsonschema.validators.validator_for(schema_json)(schema_json)

    @property
    def app_id(self) -> str:
        return self.folder.name

    def analyze(self) -> typing.Generator[str]:
        try:
            folder_decomposer = FolderDecomposer(self.folder)
            manifest_path = folder_decomposer.observe(self.app_id + ".yml")
            if not manifest_path:
                yield Remark.todo("Cannot find manifest {manifest_path!r}")
                return
            manifest_data = yaml.safe_load(manifest_path.read_text())
            if type(manifest_data) != dict:
                yield Remark.todo("manifest is not a YAML object")
                return
            for err in Flatpak.schema().iter_errors(manifest_data):
                yield Remark.todo(err)
            manifest_decomposer = ManifestDecomposer(manifest_data)
            manifest_app_id = manifest_decomposer.observe("app-id")
            if manifest_app_id == self.app_id:
                yield Remark.note(f"Application ID: {self.app_id!r}")
            else:
                yield Remark.todo(
                    f"Mismatched app-id: {manifest_app_id!r} versus {self.app_id!r}"
                )

            sdk, runtime = manifest_decomposer.observe(
                "sdk"
            ), manifest_decomposer.observe("runtime")
            for well_known in WELL_KNOWN_RUNTIMES:
                if well_known.sdk == sdk and well_known.runtime == runtime:
                    runtime_version = manifest_decomposer.observe("runtime-version")
                    if well_known.version == runtime_version:
                        yield Remark.note(
                            f"Uses well-known up-to-date {well_known.name} runtime version {runtime_version}"
                        )
                    else:
                        yield Remark.todo(
                            f"Uses well-known but outdated {well_known.name} runtime version {runtime_version}"
                        )
                    break
            else:
                yield Remark.todo(
                    f"Runtime {runtime!r} and SDK {sdk!r} are NOT well-known"
                )

            baseapp = manifest_decomposer.observe("base")
            if baseapp is None:
                yield Remark.note("No BaseApp selected; using runtime only.")
            else:
                for well_known in WELL_KNOWN_BASEAPPS:
                    if well_known.package == baseapp:
                        baseapp_version = manifest_decomposer.observe("base-version")
                        if baseapp_version == well_known.version:
                            yield Remark.note(
                                f"Uses well-known up-to-date {well_known.name} BaseApp version {baseapp_version}"
                            )
                        else:
                            yield Remark.todo(
                                f"Uses well-known but outdated {well_known.name} BaseApp version {baseapp_version}"
                            )
                        break
                else:
                    yield Remark.todo(f"BaseApp {baseapp!r} is NOT well-known")

            for key in manifest_decomposer.unobserved():
                yield Remark.todo(
                    f"Unhandled key: {key!r} with value starting {repr(manifest_decomposer.manifest[key])[:100]}"
                )
            for file in folder_decomposer.unobserved():
                yield Remark.todo(f"Unhandled file: {file.name!r}")
        except BaseException as e:
            yield str(e)


@app.command()
def main(target_dir: typing.Annotated[str, typer.Argument()] = None):
    flatpak = Flatpak(pathlib.Path(target_dir if target_dir else "."))
    notes = list(flatpak.analyze())
    for remark in notes:
        if not remark.action_needed:
            print("-", remark.message)
    print()
    for remark in notes:
        if remark.action_needed:
            print("- [ ]", remark.message)
    if not notes:
        raise NotImplementedError
