.PHONY: install seed dev test eval results-check docs-check web-test

install:
	pip install -r requirements.txt
	cd web && npm install

seed:
	cd backend && WATCHER_DB_PATH=../watcher.db python -m watcher.seed

dev: seed
	(cd backend && WATCHER_DB_PATH=../watcher.db python -m watcher.seed --serve-only) & \
	(cd backend && WATCHER_DB_PATH=../watcher.db WATCHER_SSRF_ALLOWLIST=127.0.0.1 WATCHER_MIN_HOST_INTERVAL_S=0 python -m uvicorn watcher.api:create_app --factory --host 127.0.0.1 --port 8000) & \
	(cd web && npm run dev)

test:
	python -m pytest -q

eval:
	python -m eval.run --model llama3.1:8b --split heldout --runs 3

results-check:
	python -m eval.check_results

docs-check:
	python scripts/check_docs.py

web-test:
	cd web && npm test
