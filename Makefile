PY ?= python

setup:
	$(PY) -m pip install -r requirements-dev.txt
	$(PY) scripts/make_policy_pdfs.py
	$(PY) scripts/seed_db.py

test:
	$(PY) -m pytest -q

eval-retrieval:
	$(PY) -m eval.run_eval --modes retrieval

eval:
	$(PY) -m eval.run_eval --modes retrieval baseline agent

serve:
	uvicorn app.api:app --reload
