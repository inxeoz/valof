PYTHON ?= python3

.PHONY: check check-backend check-frontend check-demo

check: check-backend check-frontend check-demo

check-backend:
	cd backend && uv run --extra dev ruff check app tests ../scripts
	cd backend && uv run --extra dev pytest -q

check-frontend:
	cd frontend && npm run typecheck
	cd frontend && npm run lint
	cd frontend && npm run test
	cd frontend && npm run build

check-demo:
	$(PYTHON) scripts/offer_trust_demo.py --env-file $(if $(wildcard backend/.env.local),backend/.env.local,backend/.env)
