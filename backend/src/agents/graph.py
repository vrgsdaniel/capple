from typing import Any

from langgraph.graph import StateGraph, START, END
from pydantic import BaseModel, Field

from src.agents.state import ChatState


class GraphContext(BaseModel):
    db_client: Any = Field(exclude=True)
    household_id: str = ""
    user_id: str = ""


def build_graph():
    """Build the chat graph: parse input, compose the system prompt, then run the planning agent."""
    from src.agents.nodes.agent import planning_agent_node, PLANNING_AGENT_NODE
    from src.agents.nodes.system_prompt import (
        system_prompt_node,
        SYSTEM_PROMPT_NODE,
    )
    from src.agents.nodes.input_router import PARSE_USER_INPUT_NODE, parse_user_input_node

    graph = StateGraph(ChatState)

    # Core nodes
    graph.add_node(PARSE_USER_INPUT_NODE, parse_user_input_node)
    graph.add_node(SYSTEM_PROMPT_NODE, system_prompt_node)
    graph.add_node(PLANNING_AGENT_NODE, planning_agent_node)

    # Static workflow edges
    graph.add_edge(START, PARSE_USER_INPUT_NODE)
    graph.add_edge(PARSE_USER_INPUT_NODE, SYSTEM_PROMPT_NODE)
    graph.add_edge(SYSTEM_PROMPT_NODE, PLANNING_AGENT_NODE)
    graph.add_edge(PLANNING_AGENT_NODE, END)

    return graph.compile()
