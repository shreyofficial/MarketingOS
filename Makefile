# MarketingOS — Quick Commands
# Built by OsmoSync -- osmosync.com

SAMPLE_DIR = sample_data
OUTPUT_DIR = output
CONVERT_DIR = convert
ENGAGE_DIR = engage
NURTURE_DIR = nurture

.PHONY: normalize filter check-copy dedup enrich route score segment full clean help

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}'

normalize: ## Normalize sample CSV data (zero config needed)
	@mkdir -p $(OUTPUT_DIR)
	python3 $(CONVERT_DIR)/normalize/normalize_csv.py $(SAMPLE_DIR)/sample_leads.csv -o $(OUTPUT_DIR)/normalized.csv

normalize-messy: ## Normalize the messy sample CSV (tests BOM, encoding, mixed headers)
	@mkdir -p $(OUTPUT_DIR)
	python3 $(CONVERT_DIR)/normalize/normalize_csv.py $(SAMPLE_DIR)/sample_leads_messy.csv -o $(OUTPUT_DIR)/normalized_messy.csv

preview: ## Preview column mapping without writing output
	python3 $(CONVERT_DIR)/normalize/normalize_csv.py $(SAMPLE_DIR)/sample_leads.csv --preview

filter: ## Run ICP filter on normalized data
	@mkdir -p $(OUTPUT_DIR)/filtered
	python3 $(CONVERT_DIR)/filter/icp_filter.py $(OUTPUT_DIR)/normalized.csv --config $(CONVERT_DIR)/filter/icp.yaml --output-dir $(OUTPUT_DIR)/filtered/

dedup: ## Deduplicate normalized leads
	@mkdir -p $(OUTPUT_DIR)
	python3 $(CONVERT_DIR)/dedup/deduplicator.py $(OUTPUT_DIR)/normalized.csv -o $(OUTPUT_DIR)/deduped.csv

enrich: ## Run enrichment waterfall on normalized data
	@mkdir -p $(OUTPUT_DIR)
	python3 $(CONVERT_DIR)/enrich/enrichment_waterfall.py $(OUTPUT_DIR)/normalized.csv -o $(OUTPUT_DIR)/enriched.csv

check-copy: ## Check a text file for AI writing patterns (usage: make check-copy FILE=email.txt)
	python3 $(ENGAGE_DIR)/copy/anti_ai_checker.py $(FILE)

check-sample: ## Run anti-AI checker on sample outreach text
	@echo "Hi there, I wanted to reach out because I believe our solution could significantly streamline your operations. Furthermore, we have helped numerous companies optimize their workflows -- resulting in dramatically improved efficiency. Would love to schedule a call to discuss!" | python3 $(ENGAGE_DIR)/copy/anti_ai_checker.py --stdin

score: ## Score subscriber engagement
	python3 $(NURTURE_DIR)/sync/engagement_scorer.py $(FILE) -o $(OUTPUT_DIR)/scored.csv

segment: ## Segment leads into newsletter tiers
	@mkdir -p $(OUTPUT_DIR)/segments
	python3 $(NURTURE_DIR)/segment/segmenter.py $(OUTPUT_DIR)/filtered/qualified.csv --output-dir $(OUTPUT_DIR)/segments/

headline: ## Parse a LinkedIn headline (usage: make headline TEXT="CEO @ Acme Corp")
	python3 $(CONVERT_DIR)/enrich/headline_parser.py "$(TEXT)"

full: normalize dedup enrich filter ## Run full convert pipeline on sample data
	@echo ""
	@echo "Full pipeline complete. Results in $(OUTPUT_DIR)/"

clean: ## Remove all output files
	rm -rf $(OUTPUT_DIR)

demo: ## Run a quick demo of the key features
	@echo "=== MarketingOS Demo ==="
	@echo ""
	@echo "--- Step 1: Normalize messy CSV ---"
	@mkdir -p $(OUTPUT_DIR)
	@python3 $(CONVERT_DIR)/normalize/normalize_csv.py $(SAMPLE_DIR)/sample_leads_messy.csv -o $(OUTPUT_DIR)/normalized.csv
	@echo ""
	@echo "--- Step 2: Deduplicate ---"
	@python3 $(CONVERT_DIR)/dedup/deduplicator.py $(OUTPUT_DIR)/normalized.csv -o $(OUTPUT_DIR)/deduped.csv
	@echo ""
	@echo "--- Step 3: Filter by ICP ---"
	@mkdir -p $(OUTPUT_DIR)/filtered
	@python3 $(CONVERT_DIR)/filter/icp_filter.py $(OUTPUT_DIR)/deduped.csv --config $(CONVERT_DIR)/filter/icp.yaml --output-dir $(OUTPUT_DIR)/filtered/
	@echo ""
	@echo "--- Step 4: Check outreach copy ---"
	@echo "Hi there, I wanted to reach out -- I believe we can significantly optimize your workflow. Furthermore, our solution has helped numerous companies. Would love to connect!" | python3 $(ENGAGE_DIR)/copy/anti_ai_checker.py --stdin
	@echo ""
	@echo "=== Demo complete. See $(OUTPUT_DIR)/ for results ==="
