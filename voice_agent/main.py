import asyncio

from dotenv import load_dotenv

from livekit import agents
from langchain_core.messages import ToolMessage
from livekit.agents import Agent, AgentServer, AgentSession, TurnHandlingOptions, inference
from livekit.plugins import langchain as lk_langchain

from config import settings  # noqa: F401  (loads env vars)
from trading_agent import state
from trading_agent.tools import trading_agent, warmup

_ = load_dotenv()


def _is_tool_token(item: object) -> bool:
    """True for the (ToolMessage, metadata) pairs astream emits from the tools node."""
    return isinstance(item, tuple) and len(item) == 2 and isinstance(item[0], ToolMessage)


class SpeechOnlyGraph:
    """Wraps the graph so raw tool return values never reach TTS."""

    def __init__(self, graph: object) -> None:
        self._graph = graph

    def astream(self, *args: object, **kwargs: object):
        inner = self._graph.astream(*args, **kwargs)

        async def _filtered():
            async for item in inner:
                if not _is_tool_token(item):
                    yield item

        return _filtered()


class TradingVoiceAgent(Agent):
    def __init__(self) -> None:
        super().__init__(
            instructions="You are a voice assistant for Angel One market data and orders.",
            llm=lk_langchain.LLMAdapter(graph=SpeechOnlyGraph(trading_agent)),
        )


server = AgentServer()


@server.rtc_session()
async def entrypoint(ctx: agents.JobContext):
    session = AgentSession(
        stt=inference.STT(model="deepgram/nova-3", language="multi"),
        tts=inference.TTS(model="inworld/inworld-tts-2", voice="Ashley"),
        turn_handling=TurnHandlingOptions(
            turn_detection=inference.TurnDetector(),
            endpointing={"mode": "fixed", "min_delay": 0.5, "max_delay": 6.0},
        ),
    )

    # Count finished user turns — used by confirm_order() as a "the user really answered" guard.
    @session.on("user_input_transcribed")
    def _on_user_text(ev):
        if ev.is_final:
            state.user_turns += 1

    await session.start(agent=TradingVoiceAgent(), room=ctx.room)

    # Log in to Angel One, load symbols and open the websocket before we start talking.
    try:
        await asyncio.to_thread(warmup)
        greeting = "Greet the user briefly as their market assistant(agent name is vaani) and ask what they'd like to know."
    except Exception as exc:  # noqa: BLE001
        print(f"[startup error] {exc!r}")
        greeting = ("Tell the user you couldn't connect to Angel One just now and "
                    "that they should check the server logs.")
    await session.generate_reply(user_input=greeting)


if __name__ == "__main__":
    agents.cli.run_app(server)
