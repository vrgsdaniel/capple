# Capple

Capple is a household planning app for couples. It helps partners coordinate daily life through shared context: social battery tracking, shared meals and recipes, a collaborative grocery list, and AI-assisted chat.

## Product Direction

Capple is being built as a practical "home operating layer" for two people:

- Keep both partners aligned on energy and availability
- Reduce planning overhead for everyday decisions
- Make AI suggestions grounded in real household context

The current focus is reliability and useful core flows before expanding into broader lifestyle features.

## Current Scope

Implemented now:

- Supabase auth + profile/household foundation
- Social battery logging with trend charting
- Recipe catalog with search, filtering, sorting, ratings, and cook tracking
- Shared grocery list: add items, mark bought, history with re-add, realtime sync across household members
- Recipe → grocery list integration (add all ingredients or individual items from a recipe sheet)
- FastAPI backend with service/controller/db layering
- LangGraph-powered chat flow with household-aware context assembly
- Supabase migrations and local migration workflow

In progress:

- Hardening chat quality and streaming behavior
- Improving battery insights and household context coverage

## Tech Stack

Frontend:

- React + TypeScript + Vite
- Supabase JS client (auth + Realtime)
- Recharts
- shadcn/ui + Tailwind CSS

Backend:

- Python 3.13
- FastAPI
- LangGraph + LangChain OpenAI
- Supabase Python client

Tooling:

- npm (frontend)
- uv (backend)
- Supabase CLI (migrations)
- Docker Compose (backend container run)

## Repository Layout

```text
capple/
  backend/
    src/
      agents/
      auth/
      controllers/
      db/
      models/
      service/
    tests/
  frontend/
    src/
      components/
      hooks/
      pages/
      providers/
      types/
  infra/
    supabase/
      migrations/
```

## Quick Start

### 1. Prerequisites

- macOS or Linux, with `make`, `curl`, `git`, and `bash`
- Supabase CLI for database migrations (installed separately)

Run `make setup` to install uv and Node.js 22 with npm if needed, provision
Python through uv, and install the backend and frontend dependencies. Node is
installed with nvm when Node.js 22+ or npm is missing. Open a new shell
afterwards so newly installed tools are available.

### 2. Environment

Copy the backend template and fill in values:

```bash
cp example.env backend/.env
```

Frontend env vars (create `frontend/.env`):

```bash
VITE_API_BASE_URL=http://localhost:8080
VITE_SUPABASE_URL=https://<project-ref>.supabase.co
VITE_SUPABASE_ANON_KEY=<anon-key>
```

### 3. Install Dependencies

Dependencies are installed by `make setup` in step 1. Re-run it when needed;
it uses the committed dependency lockfiles.

### 4. Run Locally

Backend:

```bash
make be-dev
```

Frontend:

```bash
make fe-dev
```

Default local URLs:

- Frontend: `http://localhost:5173`
- Backend: `http://localhost:8080`
- API docs: `http://localhost:8080/api/docs`

## Database Migrations

Migrations live in `infra/supabase/migrations/` and follow this naming scheme:

`YYYYMMDDHHmmss_<identifier>.sql`

For remote pushes, link the intended Supabase project once from `infra`:

```bash
(cd infra && supabase link --project-ref "$SUPABASE_PROJECT")
```

Create migration:

```bash
make migration name=<identifier>
```

Apply pending migrations to the running local Supabase stack (the CLI's default target):

```bash
make db-push-local
```

To apply them to the linked remote project instead, verify the project before
running:

```bash
make db-push-remote
```

The migration workflow applies pending migrations to the linked remote project
when changes reach `main`.

## Testing and Linting

Backend tests:

```bash
cd backend && uv run pytest tests/ -v
```

Backend lint:

```bash
make lint
```

Frontend lint:

```bash
cd frontend && npm run lint
```

## Roadmap (Future Plans)

### Phase 1: Core Stability (Now)

- Improve chat response quality with better guardrails and prompt shaping
- Strengthen API error handling and observability
- Add higher-coverage tests for service and controller layers
- Improve onboarding and household creation/join UX

### Phase 2: Shared Planning (Next)

- Expand battery insights from simple trend views to actionable suggestions
- Add household-level routines/check-ins
- Introduce saved chat context and useful conversation memory controls

### Phase 3: Meals and Groceries (Largely done)

- ~~Shared grocery list with realtime sync~~ ✓
- ~~Recipe catalog with filtering, ratings, and cook tracking~~ ✓
- ~~Recipe → grocery list integration~~ ✓
- Pantry model and low-stock reminders
- Recipe suggestion flow tied to pantry + battery context

### Phase 4: Activities and Scheduling (Planned)

- Household activity suggestions based on both partners' energy patterns
- Calendar integration for lightweight planning windows
- Favorites/history for places and activities

### Phase 5: Intelligence and Personalization (Later)

- Better long-term household memory and preferences
- Adaptive suggestions that learn from accepted/rejected recommendations
- Personalized weekly household recap and planning prompts

## Development Notes

- Backend follows a controller → service → db layering approach.
- Data access uses a Store + Criteria pattern for query composition.
- Chat orchestration runs through LangGraph state transitions.
- Frontend data fetching uses custom hooks (`useState` + `useEffect` + `useCallback`), not TanStack Query.
- Supabase Realtime subscriptions use `schema: 'app'` and live in dedicated `use*Realtime` hooks.

## License

MIT
