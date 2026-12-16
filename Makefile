IMAGE := bom-agent
XLSX  := Pamela (Lincoln) - CMC - Priced BOM and Estimate.xlsx

-include .env
export

.PHONY: run build db check-key

run: check-key db
	docker run --rm -it -p 8000:8000 -v "$(CURDIR)/data:/data" -e OPENAI_API_KEY -e BOM_MODEL $(IMAGE)

check-key:
	@test -n "$$OPENAI_API_KEY" || { echo "OPENAI_API_KEY is not set. Export it or add it to .env"; exit 1; }

build:
	docker build -t $(IMAGE) .

# Rebuild the DB only when it's missing or older than the workbook.
db: build
	@mkdir -p data
	@if [ ! data/bom.db -nt "$(XLSX)" ]; then \
		echo "Building data/bom.db from the workbook..."; \
		cp "$(XLSX)" data/workbook.xlsx && \
		docker run --rm -v "$(CURDIR)/data:/data" $(IMAGE) python load_excel.py /data/workbook.xlsx --db /data/bom.db; \
	fi
