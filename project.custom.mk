## gen-manuals-module – Generate Python user manuals
.PHONY: gen-manuals-module
gen-manuals-module:
	uv run --no-sync python manuals/generate.py generate

## check-manuals-generated – Check generated manuals against Markdown sources
.PHONY: check-manuals-generated
check-manuals-generated:
	uv run --no-sync python manuals/generate.py check

## clean-manuals – Remove generated Python manual modules
.PHONY: clean-manuals
clean-manuals:
	rm -f snappy/application/resources/manuals_index.py snappy/application/resources/manuals_it.py snappy/application/resources/manuals_en.py
