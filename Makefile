MIGRATIONS_DIR := infra/supabase/migrations

# Install user-local tooling and project dependencies.
.PHONY: setup
setup:
	@set -e; \
	command -v curl >/dev/null || { echo "Install curl before running make setup." >&2; exit 1; }; \
	export PATH="$$HOME/.local/bin:$$PATH"; \
	if ! command -v uv >/dev/null; then \
		installer=$$(mktemp); \
		trap 'rm -f "$$installer"' EXIT; \
		curl -LsSf https://astral.sh/uv/install.sh -o "$$installer"; \
		sh "$$installer"; \
		rm -f "$$installer"; trap - EXIT; \
	fi; \
	if ! command -v node >/dev/null || ! command -v npm >/dev/null || [ "$$(node -p 'Number(process.versions.node.split(".")[0])')" -lt 22 ]; then \
		export NVM_DIR="$${NVM_DIR:-$$HOME/.nvm}"; \
		if [ ! -s "$$NVM_DIR/nvm.sh" ]; then \
			command -v git >/dev/null || { echo "Install git before running make setup." >&2; exit 1; }; \
			installer=$$(mktemp); \
			trap 'rm -f "$$installer"' EXIT; \
			curl -LsSf https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh -o "$$installer"; \
			bash "$$installer"; \
			rm -f "$$installer"; trap - EXIT; \
		fi; \
		. "$$NVM_DIR/nvm.sh"; \
		nvm install 22; \
		nvm alias default 22; \
	fi; \
	command -v npm >/dev/null || { echo "npm is missing from the Node.js installation; reinstall Node.js with nvm." >&2; exit 1; }; \
	(cd backend && uv sync --frozen --group test); \
	(cd frontend && npm ci); \
	echo "Setup complete. Open a new shell to load newly installed tools."

# Usage: make migration name=add_users_table
.PHONY: migration
migration:
	@test -n "$(name)" || (echo "Error: provide a name, e.g. make migration name=add_users_table" && exit 1)
	@ts=$$(date +%Y%m%d%H%M%S) && \
	file="$(MIGRATIONS_DIR)/$${ts}_$(name).sql" && \
	touch "$$file" && \
	echo "Created $$file"

# Run: make be-dev
.PHONY: be-dev
be-dev:
	cd backend && uv run uvicorn src.main:app --reload --host 0.0.0.0 --port 8080

# Run: make fe-dev [port=3000]
.PHONY: fe-dev
fe-dev:
	cd frontend && npm run dev $(if $(port),-- --port $(port),)

# Run: make docker-build  (runs test stage, fails if lint/tests fail)
.PHONY: docker-build
docker-build:
	docker build --target test -t capple-backend:test ./backend

# Run: make docker-up
.PHONY: docker-up
docker-up:
	docker compose up --build

# Run: make docker-down
.PHONY: docker-down
docker-down:
	docker compose down

# Run: make lint
.PHONY: lint
lint:
	$(MAKE) be-lint

# Run: make be-lint
.PHONY: be-lint
be-lint:
	cd backend && uv run ruff check .

# Run: make be-format
.PHONY: be-format
be-format:
	cd backend && uv run ruff check --fix .

# Run: make be-test
.PHONY: be-test
be-test:
	cd backend && uv run pytest

# Run: make fe-test
.PHONY: fe-test
fe-test:
	cd frontend && npm run test -- --runInBand

# Run: make db-push-local
.PHONY: db-push-local
db-push-local:
	cd infra && supabase db push

# Run: make db-push-remote
.PHONY: db-push-remote
db-push-remote:
	cd infra && supabase db push --remote
