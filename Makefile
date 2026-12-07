.PHONY: help up down logs ps demo prod test

help:          ## List targets
	@grep -E '^[a-z]+:.*##' Makefile | sed 's/:.*##/\t/'

up:            ## Build and start the stack on http://localhost:8080
	@test -f .env || cp .env.example .env
	docker compose up -d --build

down:          ## Stop the stack (data volumes are kept)
	docker compose down

logs:          ## Follow API and worker logs
	docker compose logs -f api worker

ps:            ## Show service status
	docker compose ps

demo:          ## Drive demo applications through every workflow stage
	docker compose exec api python scripts/demo_flow.py --base http://localhost:8000

prod:          ## Start with production overrides
	docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build

test:          ## Backend tests and frontend type-check + build
	cd backend && python -m pytest -q
	cd frontend && npm ci && npm run build
