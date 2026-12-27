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


# From https://github.com/flatpak/flatpak-docs/blob/5a6b0c1df0921e503b75b2f6e4bdf335404c0989/docs/available-runtimes.rst
WELL_KNOWN_RUNTIMES = [
    FlatpakRuntime("Freedesktop", "org.freedesktop.Platform", "org.freedesktop.Sdk"),
    FlatpakRuntime("GNOME", "org.gnome.Platform", "org.gnome.Sdk"),
    FlatpakRuntime("KDE", "org.kde.Platform", "org.kde.Sdk"),
    FlatpakRuntime("elementary", "io.elementary.Platform", "io.elementary.Sdk"),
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
                yield "Cannot find manifest {manifest_path!r}"
                return
            manifest_data = yaml.safe_load(manifest_path.read_text())
            if type(manifest_data) != dict:
                yield "manifest is not a YAML object"
                return
            for err in Flatpak.schema().iter_errors(manifest_data):
                yield str(err)
            manifest_decomposer = ManifestDecomposer(manifest_data)
            manifest_app_id = manifest_decomposer.observe("app-id")
            if manifest_app_id == self.app_id:
                yield f"Application ID: {self.app_id!r}"
            else:
                yield f"Mismatched app-id: {manifest_app_id!r} versus {self.app_id!r}"

            sdk, runtime = manifest_decomposer.observe(
                "sdk"
            ), manifest_decomposer.observe("runtime")
            for well_known in WELL_KNOWN_RUNTIMES:
                if well_known.sdk == sdk and well_known.runtime == runtime:
                    yield f"Uses well-known {well_known.name} runtime"
                    break
            else:
                yield f"Runtime {runtime!r} and SDK {sdk!r} are NOT well-known"

            for key in manifest_decomposer.unobserved():
                yield f"Unhandled key: {key!r}"
            for file in folder_decomposer.unobserved():
                yield f"Unhandled file: {file.name!r}"
        except BaseException as e:
            yield str(e)


@app.command()
def main(target_dir: typing.Annotated[str, typer.Argument()] = None):
    flatpak = Flatpak(pathlib.Path(target_dir if target_dir else "."))
    notes = flatpak.analyze()
    for x in notes:
        print("->", x)
    if not notes:
        raise NotImplementedError
