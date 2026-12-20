# Agents Architecture

This folder contains the LangGraph-based chat orchestration for Capple.

## Workflow Pattern

- Intent routing: `parse_user_input_node` extracts structured intent and city.
- Prompt composition: `system_prompt_node` builds the system prompt from routed state.
- Single tool agent: `planning_agent` runs for every routed intent and has access to all tools.
- Streaming output: the backend streams the final chatbot response.

```mermaid
flowchart TD
	A[User Message] --> B[Parse User Input]
	B --> C[System Prompt Node]
	C --> D[Planning Agent create_agent]
	D --> E[End]
	E --> F[LLM Streamed Chat Response]
```

## Current Nodes

1. `parse_user_input`: extracts structured intent, city, confidence, and missing requirements.
2. `system_prompt_node`: composes the system prompt.
3. `planning_agent`: `create_agent` invocation with all tools.

## Tools

Tools are defined under `tools/` and exposed as LangChain tools:

- `fetch_weather_context`: weather context for a city.
- `get_city_events`: event candidates for supported cities.
- `get_battery_tool`: household battery insights for the last 30 days.
- `get_datetime_tool`: UTC + selected-city local datetime.
- `rank_city_plans`: deterministic ranking from context + events.

## Notes

- The current event adapters are deterministic stubs for Berlin and Madrid.
- The planning node does not mutate message history.
- The architecture diagram is stored as `architecture_b_multi_agent.svg` in this folder.
