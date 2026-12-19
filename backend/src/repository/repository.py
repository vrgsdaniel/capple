import re
import time
from weakref import WeakKeyDictionary

from fastapi import Request
from supabase import AsyncClient

from src.repository.criteria import Criteria
from src.repository.store import Store
from src.utils.general import timestamp
from src.utils.logger import logger as log

_HOUSEHOLD_CACHE_TTL_SECONDS = 60.0
_HOUSEHOLD_CACHE_MAX_SIZE = 2048

# Scoped per Supabase client so the shared app client caches household lookups
# while isolated test clients never leak cached entries across tests.
_HOUSEHOLD_CACHE: WeakKeyDictionary[object, dict[str, tuple[dict, float]]] = WeakKeyDictionary()


def _get_household_cache(client: object) -> dict[str, tuple[dict, float]] | None:
    try:
        cache = _HOUSEHOLD_CACHE.get(client)
        if cache is None:
            cache = {}
            _HOUSEHOLD_CACHE[client] = cache
        return cache
    except TypeError:
        return None


class Repository:
    _APP_SCHEMA = "app"
    _RECIPE_RESULT_PAGE_SIZE = 500
    _RECIPE_ID_CHUNK_SIZE = 200
    CALENDAR_EVENT_LIMIT = 1000
    CALENDAR_BIRTHDAY_LIMIT = 500
    CALENDAR_CHORE_DOT_LIMIT = 1000
    _RECIPE_SEARCH_COLUMNS = (
        "id,name,recipe_type,labels,ingredients,prep_time_minutes,cook_time_minutes,rating,image_uri,num_ratings"
    )

    def __init__(self, client: AsyncClient):
        self.client = client

    def store(self, table_name: str) -> Store:
        """Return a :class:`Store` bound to *table_name*."""
        return Store(self.client, table_name, schema_name=self._APP_SCHEMA)

    @staticmethod
    def _normalize_grocery_name(name: str) -> str:
        return re.sub(r"\s+", " ", str(name or "").lower().strip())

    @staticmethod
    def _warn_if_truncated(label: str, household_id: str, rows: list[dict], limit: int) -> None:
        """Surface a silently capped result set — an unpaginated query would otherwise just look short."""
        if len(rows) >= limit:
            log.warning(f"{label} query hit its {limit}-row cap for household {household_id}; results truncated")

    async def is_alive(self) -> bool:
        try:
            await self.store("profiles").find_one(Criteria().select("id"))
            return True
        except Exception:
            log.exception("Database connection failed")
            return False

    # --- profiles ---

    async def get_profile_by_id(self, user_id: str) -> dict | None:
        return await self.store("profiles").get_by_id(user_id)

    # --- households ---

    async def create_household(self, name: str, created_by: str) -> dict:
        return await self.store("households").insert({"name": name, "created_by": created_by})

    async def get_household_by_code(self, invite_code: str) -> dict | None:
        return await self.store("households").find_one(Criteria().eq("invite_code", invite_code))

    def _invalidate_user_household_cache(self, user_id: str) -> None:
        cache = _get_household_cache(self.client)
        if cache is not None:
            cache.pop(user_id, None)

    def _invalidate_household_cache_by_id(self, household_id: str) -> None:
        cache = _get_household_cache(self.client)
        if cache is None:
            return
        stale_users = [uid for uid, (entry, _) in cache.items() if entry.get("id") == household_id]
        for uid in stale_users:
            cache.pop(uid, None)

    async def get_household_by_user(self, user_id: str) -> dict | None:
        cache = _get_household_cache(self.client)
        now = time.monotonic()
        if cache is not None:
            cached = cache.get(user_id)
            if cached is not None:
                entry, expires_at = cached
                if now < expires_at:
                    return dict(entry)
                cache.pop(user_id, None)

        membership = await self.store("household_members").find_one(
            Criteria().eq("user_id", user_id).select("role, household_id, households(*)")
        )
        if not membership:
            return None

        household = membership.get("households")
        if isinstance(household, list):
            household = household[0] if household else None
        if not isinstance(household, dict):
            household_id = membership.get("household_id")
            if not household_id:
                return None
            household = await self.store("households").get_by_id(household_id)
            if not household:
                return None

        result = {**household, "role": membership["role"]}
        if cache is not None:
            if len(cache) >= _HOUSEHOLD_CACHE_MAX_SIZE:
                expired = [uid for uid, (_, exp) in cache.items() if exp <= now]
                for uid in expired:
                    cache.pop(uid, None)
                if len(cache) >= _HOUSEHOLD_CACHE_MAX_SIZE:
                    cache.pop(next(iter(cache)), None)
            cache[user_id] = (dict(result), time.monotonic() + _HOUSEHOLD_CACHE_TTL_SECONDS)
        return result

    async def add_member_to_household(self, household_id: str, user_id: str, role: str = "member") -> dict:
        self._invalidate_user_household_cache(user_id)
        return await self.store("household_members").insert(
            {"household_id": household_id, "user_id": user_id, "role": role}
        )

    async def get_household_members(self, user_id: str) -> list[dict]:
        return await self.store("household_member_profiles").find(
            Criteria()
            .eq("request_user_id", user_id)
            .order("created_at", ascending=True)
            .select("id, display_name, avatar_url")
        )

    async def remove_user_from_household(self, user_id: str, household_id: str) -> bool:
        self._invalidate_user_household_cache(user_id)
        result = await self.store("household_members").delete_where(
            Criteria().eq("user_id", user_id).eq("household_id", household_id)
        )
        return len(result) > 0

    async def delete_household_by_owner(self, household_id: str, user_id: str) -> bool:
        """Delete a household only if user_id matches created_by. Returns True if deleted."""
        self._invalidate_household_cache_by_id(household_id)
        result = await self.store("households").delete_where(
            Criteria().eq("id", household_id).eq("created_by", user_id)
        )
        return len(result) > 0

    async def delete_user_account(self, user_id: str) -> None:
        self._invalidate_user_household_cache(user_id)
        # Intentional: auth admin has no store/Criteria equivalent; direct client call is required.
        await self.client.auth.admin.delete_user(user_id)

    # --- battery_logs ---

    async def create_battery_log(
        self, user_id: str, household_id: str, level: int, note: str | None, effective_at: str
    ) -> dict:
        return await self.store("battery_logs").insert(
            {
                "user_id": user_id,
                "household_id": household_id,
                "level": level,
                "note": note,
                "effective_at": effective_at,
            }
        )

    async def update_battery_log(self, log_id: str, user_id: str, data: dict) -> dict | None:
        result = await self.store("battery_logs").update_where(
            Criteria().eq("id", log_id).eq("user_id", user_id),
            data,
        )
        return result[0] if result else None

    async def delete_battery_log(self, log_id: str, user_id: str) -> bool:
        result = await self.store("battery_logs").delete_where(Criteria().eq("id", log_id).eq("user_id", user_id))
        return len(result) > 0

    async def find_battery_logs_by_household(self, household_id: str, start: str, end: str) -> list[dict]:
        return await self.store("battery_logs").find(
            Criteria()
            .eq("household_id", household_id)
            .gte("effective_at", start)
            .lte("effective_at", end)
            .order("effective_at", ascending=False)
        )

    # --- recipes ---

    async def get_recipe_by_id(self, recipe_id: str) -> dict | None:
        """Get full recipe details row."""
        return await self.store("recipes").find_one(Criteria().eq("id", recipe_id))

    async def find_recipe_candidates(self, text: str | None = None) -> list[dict]:
        """Load recipe rows, using the database only to identify and rank FTS matches."""
        recipe_store = self.store("recipes")
        if not text:
            recipes = await self._find_all_recipe_rows(recipe_store, self._RECIPE_SEARCH_COLUMNS)
            for recipe in recipes:
                recipe["relevance"] = 0.0
            return recipes

        matches: list[dict] = []
        offset = 0
        while True:
            batch = await recipe_store.call_rpc(
                "match_recipes",
                {"p_text": text},
                limit=self._RECIPE_RESULT_PAGE_SIZE,
                offset=offset,
            )
            matches.extend(batch)
            if len(batch) < self._RECIPE_RESULT_PAGE_SIZE:
                break
            offset += self._RECIPE_RESULT_PAGE_SIZE

        relevance_by_id = {str(match["recipe_id"]): match["relevance"] for match in matches}
        recipe_ids = list(relevance_by_id)
        recipes: list[dict] = []
        for index in range(0, len(recipe_ids), self._RECIPE_ID_CHUNK_SIZE):
            id_batch = recipe_ids[index : index + self._RECIPE_ID_CHUNK_SIZE]
            recipes.extend(await recipe_store.find(Criteria().in_("id", id_batch).select(self._RECIPE_SEARCH_COLUMNS)))

        for recipe in recipes:
            recipe["relevance"] = relevance_by_id[str(recipe["id"])]
        return recipes

    async def find_all_recipes(self) -> list[dict]:
        """Load complete recipe rows for catalogue maintenance tasks."""
        return await self._find_all_recipe_rows(self.store("recipes"), "*")

    async def _find_all_recipe_rows(self, recipe_store: Store, columns: str) -> list[dict]:
        recipes: list[dict] = []
        offset = 0
        while True:
            batch = await recipe_store.find(
                Criteria()
                .select(columns)
                .order("id", ascending=True)
                .limit(self._RECIPE_RESULT_PAGE_SIZE)
                .offset(offset)
            )
            recipes.extend(batch)
            if len(batch) < self._RECIPE_RESULT_PAGE_SIZE:
                break
            offset += self._RECIPE_RESULT_PAGE_SIZE
        return recipes

    async def bulk_insert_recipes(self, recipes: list[dict]) -> list[dict]:
        """Insert multiple recipes in a single request."""
        return await self.store("recipes").insert(recipes)

    # --- recipe user interactions ---

    async def get_recipe_interactions(self, recipe_id: str, user_id: str) -> dict:
        """Get all interactions for a specific recipe and user. Returns dict with liked, cooked, user_rating."""
        interactions = await self.store("recipe_user_interactions").find(
            Criteria().eq("user_id", user_id).eq("recipe_id", recipe_id)
        )
        result = {"liked": False, "cooked": False, "user_rating": None}
        for interaction in interactions:
            if interaction["interaction_type"] == "liked":
                result["liked"] = True
            elif interaction["interaction_type"] == "cooked":
                result["cooked"] = True
            elif interaction["interaction_type"] == "rated":
                result["user_rating"] = interaction.get("value")
        return result

    async def get_recipes_interactions_bulk(self, recipe_ids: list[str], user_id: str) -> dict[str, dict]:
        """Get interactions for multiple recipes. Returns dict mapping recipe_id -> {liked, cooked, user_rating}."""
        if not recipe_ids:
            return {}

        interaction_store = self.store("recipe_user_interactions")
        interactions: list[dict] = []
        for index in range(0, len(recipe_ids), self._RECIPE_ID_CHUNK_SIZE):
            id_batch = recipe_ids[index : index + self._RECIPE_ID_CHUNK_SIZE]
            interactions.extend(
                await interaction_store.find(Criteria().eq("user_id", user_id).in_("recipe_id", id_batch))
            )

        result = {recipe_id: {"liked": False, "cooked": False, "user_rating": None} for recipe_id in recipe_ids}
        for interaction in interactions:
            recipe_id = interaction["recipe_id"]
            if interaction["interaction_type"] == "liked":
                result[recipe_id]["liked"] = True
            elif interaction["interaction_type"] == "cooked":
                result[recipe_id]["cooked"] = True
            elif interaction["interaction_type"] == "rated":
                result[recipe_id]["user_rating"] = interaction.get("value")

        return result

    async def has_interaction(self, recipe_id: str, user_id: str, interaction_type: str) -> bool:
        """Check if user has an interaction for recipe."""
        result = await self.store("recipe_user_interactions").find_one(
            Criteria().eq("user_id", user_id).eq("recipe_id", recipe_id).eq("interaction_type", interaction_type)
        )
        return result is not None

    async def add_interaction(
        self, recipe_id: str, user_id: str, interaction_type: str, value: int | None = None
    ) -> dict:
        """Add a user recipe interaction (like, cooked, rated)."""
        return await self.store("recipe_user_interactions").insert(
            {
                "recipe_id": recipe_id,
                "user_id": user_id,
                "interaction_type": interaction_type,
                "value": value,
            }
        )

    async def upsert_interaction(
        self, recipe_id: str, user_id: str, interaction_type: str, value: int | None = None
    ) -> dict:
        """Insert or update a user recipe interaction in a single DB call."""
        return await self.store("recipe_user_interactions").upsert(
            {
                "recipe_id": recipe_id,
                "user_id": user_id,
                "interaction_type": interaction_type,
                "value": value,
            },
            on_conflict="user_id,recipe_id,interaction_type",
        )

    async def remove_interaction(self, recipe_id: str, user_id: str, interaction_type: str) -> bool:
        """Remove a user recipe interaction."""
        criteria = (
            Criteria().eq("user_id", user_id).eq("recipe_id", recipe_id).eq("interaction_type", interaction_type)
        )
        result = await self.store("recipe_user_interactions").delete_where(criteria)
        return len(result) > 0

    # --- grocery items ---

    async def find_grocery_items(self, household_id: str, bought: bool, limit: int | None = None) -> list[dict]:
        criteria = (
            Criteria().eq("household_id", household_id).eq("bought", bought).order("created_at", ascending=False)
        )
        if limit is not None:
            criteria = criteria.limit(limit)
        return await self.store("grocery_items").find(criteria)

    async def find_active_grocery_item(self, household_id: str, norm_name: str) -> dict | None:
        return await self.store("grocery_items").find_one(
            Criteria().eq("household_id", household_id).eq("bought", False).eq("normalized_name", norm_name)
        )

    async def get_grocery_item(self, item_id: str, household_id: str) -> dict | None:
        return await self.store("grocery_items").find_one(
            Criteria().eq("id", item_id).eq("household_id", household_id)
        )

    async def create_grocery_item(
        self,
        household_id: str,
        name: str,
        qty: str | None = None,
        added_by: str | None = None,
        source_recipe_id: str | None = None,
    ) -> dict:
        data: dict = {
            "household_id": household_id,
            "name": name,
            "normalized_name": self._normalize_grocery_name(name),
        }
        if qty is not None:
            data["qty"] = qty
        if added_by is not None:
            data["added_by"] = added_by
        if source_recipe_id is not None:
            data["source_recipe_id"] = source_recipe_id
        return await self.store("grocery_items").insert(data)

    async def update_grocery_item(self, item_id: str, data: dict, household_id: str | None = None) -> dict | None:
        update_data = dict(data)
        if "name" in update_data and isinstance(update_data["name"], str):
            update_data["normalized_name"] = self._normalize_grocery_name(update_data["name"])
        criteria = Criteria().eq("id", item_id)
        if household_id is not None:
            criteria = criteria.eq("household_id", household_id)
        result = await self.store("grocery_items").update_where(criteria, update_data)
        return result[0] if result else None

    async def delete_grocery_item(self, item_id: str, household_id: str | None = None) -> bool:
        criteria = Criteria().eq("id", item_id)
        if household_id is not None:
            criteria = criteria.eq("household_id", household_id)
        result = await self.store("grocery_items").delete_where(criteria)
        return len(result) > 0

    async def get_recipe_titles_by_ids(self, recipe_ids: list[str]) -> dict[str, str]:
        if not recipe_ids:
            return {}
        rows = await self.store("recipes").find(Criteria().in_("id", recipe_ids).select("id,name"))
        return {row["id"]: row["name"] for row in rows}

    async def delete_bought_grocery_items(self, household_id: str) -> None:
        await self.store("grocery_items").delete_where(Criteria().eq("household_id", household_id).eq("bought", True))

    # --- tasks ---

    async def find_tasks_with_count(
        self,
        household_id: str,
        page: int = 1,
        page_size: int = 20,
        include_history: bool = True,
    ) -> tuple[list[dict], int, list[dict], int]:
        """Fetch all household tasks in one DB round-trip, then split/sort/paginate in Python."""
        criteria = Criteria().eq("household_id", household_id)
        if not include_history:
            criteria = criteria.is_("completed_at", None)

        all_tasks = await self.store("tasks").find(criteria)

        active = sorted(
            (t for t in all_tasks if t["completed_at"] is None),
            key=lambda t: (t["due_date"] is None, t["due_date"] or ""),
        )
        history = sorted(
            (t for t in all_tasks if t["completed_at"] is not None),
            key=lambda t: t["completed_at"],
            reverse=True,
        )

        offset = (page - 1) * page_size
        return (
            active[offset : offset + page_size],
            len(active),
            history[offset : offset + page_size],
            len(history),
        )

    async def get_task(self, task_id: str, household_id: str) -> dict | None:
        return await self.store("tasks").find_one(Criteria().eq("id", task_id).eq("household_id", household_id))

    async def create_task(
        self,
        household_id: str,
        name: str,
        assignee_type: str,
        assignee_id: str | None,
        due_date: str | None,
        frequency: str | None,
        created_by: str,
    ) -> dict:
        data: dict = {
            "household_id": household_id,
            "name": name,
            "assignee_type": assignee_type,
            "created_by": created_by,
        }
        if assignee_id is not None:
            data["assignee_id"] = assignee_id
        if due_date is not None:
            data["due_date"] = due_date
        if frequency is not None:
            data["frequency"] = frequency
        return await self.store("tasks").insert(data)

    async def update_task(
        self,
        task_id: str,
        data: dict,
        household_id: str | None = None,
        active_only: bool = False,
    ) -> dict | None:
        criteria = Criteria().eq("id", task_id)
        if household_id is not None:
            criteria = criteria.eq("household_id", household_id)
        if active_only:
            criteria = criteria.is_("completed_at", None)
        result = await self.store("tasks").update_where(criteria, {**data, "updated_at": timestamp()})
        return result[0] if result else None

    async def delete_task(self, task_id: str, household_id: str | None = None, active_only: bool = False) -> bool:
        criteria = Criteria().eq("id", task_id)
        if household_id is not None:
            criteria = criteria.eq("household_id", household_id)
        if active_only:
            criteria = criteria.is_("completed_at", None)
        result = await self.store("tasks").delete_where(criteria)
        return len(result) > 0

    async def find_active_task_dots(self, household_id: str, start: str, end: str) -> list[dict]:
        """Return active (uncompleted) tasks with due_date in [start, end]. Used for calendar chore badges."""
        rows = await self.store("tasks").find(
            Criteria()
            .eq("household_id", household_id)
            .is_("completed_at", None)
            .gte("due_date", start)
            .lte("due_date", end)
            .select("id, name, due_date")
            .limit(self.CALENDAR_CHORE_DOT_LIMIT)
        )
        self._warn_if_truncated("Calendar chore dots", household_id, rows, self.CALENDAR_CHORE_DOT_LIMIT)
        return rows

    # --- calendar events ---

    async def find_events_in_range(self, household_id: str, start: str, end: str) -> list[dict]:
        rows = await self.store("calendar_events").find(
            Criteria()
            .eq("household_id", household_id)
            .gte("event_date", start)
            .lte("event_date", end)
            .order("event_date", ascending=True)
            .limit(self.CALENDAR_EVENT_LIMIT)
        )
        self._warn_if_truncated("Calendar events", household_id, rows, self.CALENDAR_EVENT_LIMIT)
        return rows

    async def create_event(
        self,
        household_id: str,
        title: str,
        event_date: str,
        start_time: str | None,
        end_time: str | None,
        location: str | None,
        description: str | None,
        created_by: str,
    ) -> dict:
        data: dict = {
            "household_id": household_id,
            "title": title,
            "event_date": event_date,
            "created_by": created_by,
        }
        if start_time is not None:
            data["start_time"] = start_time
        if end_time is not None:
            data["end_time"] = end_time
        if location is not None:
            data["location"] = location
        if description is not None:
            data["description"] = description
        return await self.store("calendar_events").insert(data)

    async def update_event(self, event_id: str, data: dict, household_id: str | None = None) -> dict | None:
        # `updated_at` is maintained by the calendar_events_set_updated_at trigger, not here.
        criteria = Criteria().eq("id", event_id)
        if household_id is not None:
            criteria = criteria.eq("household_id", household_id)
        result = await self.store("calendar_events").update_where(criteria, data)
        return result[0] if result else None

    async def delete_event(self, event_id: str, household_id: str | None = None) -> bool:
        criteria = Criteria().eq("id", event_id)
        if household_id is not None:
            criteria = criteria.eq("household_id", household_id)
        result = await self.store("calendar_events").delete_where(criteria)
        return len(result) > 0

    # --- calendar birthdays ---

    async def find_birthdays_by_household(self, household_id: str) -> list[dict]:
        rows = await self.store("calendar_birthdays").find(
            Criteria()
            .eq("household_id", household_id)
            .order("person_name", ascending=True)
            .limit(self.CALENDAR_BIRTHDAY_LIMIT)
        )
        self._warn_if_truncated("Calendar birthdays", household_id, rows, self.CALENDAR_BIRTHDAY_LIMIT)
        return rows

    async def create_birthday(
        self,
        household_id: str,
        person_name: str,
        birth_month: int,
        birth_day: int,
        birth_year: int | None,
        show_year: bool,
        created_by: str,
    ) -> dict:
        return await self.store("calendar_birthdays").insert(
            {
                "household_id": household_id,
                "person_name": person_name,
                "birth_month": birth_month,
                "birth_day": birth_day,
                "birth_year": birth_year,
                "show_year": show_year,
                "created_by": created_by,
            }
        )

    async def update_birthday(self, birthday_id: str, data: dict, household_id: str | None = None) -> dict | None:
        # `updated_at` is maintained by the calendar_birthdays_set_updated_at trigger, not here.
        criteria = Criteria().eq("id", birthday_id)
        if household_id is not None:
            criteria = criteria.eq("household_id", household_id)
        result = await self.store("calendar_birthdays").update_where(criteria, data)
        return result[0] if result else None

    async def delete_birthday(self, birthday_id: str, household_id: str | None = None) -> bool:
        criteria = Criteria().eq("id", birthday_id)
        if household_id is not None:
            criteria = criteria.eq("household_id", household_id)
        result = await self.store("calendar_birthdays").delete_where(criteria)
        return len(result) > 0


def get_repository(request: Request) -> Repository:
    """FastAPI dependency that returns a Repository backed by the shared async client."""
    return Repository(request.app.state.store_client)
