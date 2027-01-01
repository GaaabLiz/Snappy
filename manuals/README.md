# Snappy user manuals

The Markdown files in `manuals/it/` and `manuals/en/` are the editable source of the in-app user guide. `index.json` defines the shared stable topic IDs, section order, and localized section names.

After editing articles or the index, run `make generate` to regenerate the versioned Python modules in `snappy/application/resources/`. Run `make check-manuals-generated` to detect stale generated files. The normal `make test` command runs that check before pytest.

Use the same relative article paths in both languages. Keep article IDs stable when translating or changing titles, use relative Markdown links, and avoid screenshots unless they are essential to explain an operation. Do not edit the generated `snappy/application/resources/manuals_*.py` files by hand.

The generator lives here because it is specific to Snappy. The reusable Make targets live in the Python CI Make template, while `project.mk` selects the generation and validation hooks and `project.custom.mk` defines their implementations.
