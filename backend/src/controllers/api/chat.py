from typing import Annotated, AsyncIterable
from fastapi import APIRouter, Depends, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent

from src.controllers.api.users import get_current_user
from src.models.user import CurrentUser
from src.repository.repository import Repository, get_repository
from src.models.chat import ChatRequest
from src.service.chat import ChatService
from src.service.users import UserService
from src.agents.llm.chatbot import Chatbot, ChatbotFactory
from src.settings import get_llm_settings
from src.errors import NotFoundException
from src.utils.logger import logger as log

router = APIRouter(tags=["chat"])


def get_chatbot(request: Request) -> Chatbot:
    """Provide the shared chatbot instance from app state, creating it on first use if absent."""
    chatbot = getattr(request.app.state, "chatbot", None)
    if chatbot is None:
        chatbot = ChatbotFactory.create_chatbot(get_llm_settings().provider)
        request.app.state.chatbot = chatbot
    return chatbot


def get_chat_graph(request: Request):
    """Get compiled chat graph from FastAPI app state."""
    return request.app.state.chat_graph


async def get_chat_service(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    repo: Annotated[Repository, Depends(get_repository)],
    chatbot: Annotated[Chatbot, Depends(get_chatbot)],
    graph=Depends(get_chat_graph),
) -> ChatService:
    """Create a ChatService with all dependencies injected.

    Retrieves the user's household and raises NotFoundException if user
    doesn't belong to a household.
    """
    user_id = str(current_user.id)
    user_service = UserService(repo)
    household = await user_service.get_user_household(user_id)

    if not household:
        raise NotFoundException("User must belong to a household to use chat")

    return ChatService(user_id, household["id"], repo, chatbot, graph)


def convert_history_to_dict(history):
    """Convert message history to dict format expected by the service."""
    return [{"role": m.role, "content": m.content} for m in history]


@router.post("/api/chat", response_class=EventSourceResponse)
async def chat(
    body: ChatRequest,
    chat_service: Annotated[ChatService, Depends(get_chat_service)],
) -> AsyncIterable[ServerSentEvent]:
    """Stream chat responses using the LangGraph-powered chat service."""
    user_id = chat_service.user_id
    household_id = chat_service.household_id

    log.info(f"Starting chat for user {user_id} in household {household_id} with message: {body.message}")

    stream_iter = chat_service.stream_response(body.message, convert_history_to_dict(body.history))
    first_content = None

    yield ServerSentEvent(comment="stream of chat updates")

    try:
        first_content = await stream_iter.__anext__()
    except StopAsyncIteration:
        first_content = None
    except NotFoundException as e:
        log.exception(f"Chat not found error: {e}")
        yield ServerSentEvent(data=f"Error: {str(e)}", event="error")
        return
    except Exception as e:
        log.exception(f"Chat stream setup error: {e}")
        yield ServerSentEvent(data="Something went wrong. Please try again.", event="error")
        return

    try:
        event_id = 1
        if first_content is not None:
            yield ServerSentEvent(data=first_content, event="message", id=str(event_id))
            event_id += 1

        async for content in stream_iter:
            yield ServerSentEvent(data=content, event="message", id=str(event_id))
            event_id += 1

        yield ServerSentEvent(data="[DONE]", event="done")
        log.info(f"Chat stream completed for user {user_id} in household {household_id}")
    except NotFoundException as e:
        log.exception(f"Chat not found error: {e}")
        yield ServerSentEvent(data=f"Error: {str(e)}", event="error")
    except Exception as e:
        log.exception(f"Chat stream error: {e}")
        yield ServerSentEvent(data="Something went wrong. Please try again.", event="error")
