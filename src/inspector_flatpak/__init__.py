import functools
import importlib.resources
import json
import pathlib

import jsonschema
import yaml
import typer

from . import schema

app = typer.Typer()


class Flatpak:
	def __init__(self, folder: pathlib.Path):
		self.folder = folder.resolve()

	@staticmethod
	@functools.cache
	def schema() -> jsonschema.validators.Validator:
		schema_json = json.loads(importlib.resources.read_text(schema, "flatpak-manifest.schema.json"))
		return jsonschema.validators.validator_for(schema_json)(schema_json)

	@property
	def appid(self) -> str:
		return self.folder.name

	@property
	def manifest(self) -> pathlib.Path:
		return self.folder / (self.appid + ".yml")

	@functools.cached_property
	def manifest_data(self) -> typing.Any:
		try:
			return yaml.safe_load(self.manifest.read_text())
		except yaml.YAMLError as e:
			return e

	def analyze(self) -> typing.Generator[str]:
		try:
			for err in Flatpak.schema().iter_errors(self.manifest_data):
				yield str(err)
		except BaseException as e:
			yield str(e)


@app.command()
def main():
	flatpak = Flatpak(pathlib.Path("."))
	# unclaimed = set(folder.iterdir())
	notes = flatpak.analyze()
	for x in notes:
		print("->", x)
	if not notes:
		raise NotImplementedError
