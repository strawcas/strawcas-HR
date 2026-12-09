import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from screening_agent.assessment import Assessment
from screening_agent.instructions import GOAL
from screening_agent.tools import CheckTool, Sources, read_tools, schemas


@dataclass(frozen=True)
class Call:
    id: str
    name: str
    arguments: str


Infer = Callable[[list[dict[str, object]], list[dict[str, object]], str], list[Call]]


class State(TypedDict):
    messages: list[dict[str, object]]
    calls: list[Call]
    result: Assessment | None


def assess(sources: Sources, infer: Infer, check_tool: CheckTool, max_turns: int) -> Assessment:
    tools = read_tools(sources)
    declarations = schemas(tools)

    def reasoning(state: State) -> dict[str, object]:
        expected = "read_screening_evidence" if len(state["messages"]) == 2 else "submit_assessment"
        calls = infer(state["messages"], declarations, expected)
        if len(calls) != 1 or calls[0].name != expected:
            raise ValueError("Screening model returned an unexpected tool call.")
        if expected == "read_screening_evidence":
            call = calls[0]
            arguments = json.loads(call.arguments)
            # The NVIDIA endpoint can wrap the empty argument object in a string parameter.
            if arguments not in ({}, {"parameter": "{}"}):
                raise ValueError("Screening model supplied unsupported tool arguments.")
            calls = [Call(call.id, call.name, "{}")]
        messages = [
            *state["messages"],
            {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {"name": call.name, "arguments": call.arguments},
                    }
                    for call in calls
                ],
            },
        ]
        return {"calls": calls, "messages": messages}

    def execute(state: State) -> dict[str, object]:
        messages = state["messages"].copy()
        for call in state["calls"]:
            with check_tool(call.name):
                if call.name == "submit_assessment":
                    payload = json.loads(call.arguments)
                    if (
                        isinstance(payload, dict)
                        and payload.keys() == {"parameter"}
                        and isinstance(payload["parameter"], str)
                    ):
                        payload = json.loads(payload["parameter"])
                    return {"result": Assessment.model_validate(payload)}
                if call.name not in tools or json.loads(call.arguments) != {}:
                    raise ValueError("Screening model supplied unsupported tool arguments.")
                tool_result = str(tools[call.name].invoke({}))
                messages.append({"role": "tool", "tool_call_id": call.id, "content": tool_result})
        return {"messages": messages}

    graph = StateGraph(State)
    graph.add_node("reasoning", reasoning)
    graph.add_node("tools", execute)
    graph.add_edge(START, "reasoning")
    graph.add_edge("reasoning", "tools")
    graph.add_conditional_edges(
        "tools", lambda state: END if state["result"] is not None else "reasoning"
    )
    result = graph.compile().invoke(
        {
            "messages": [
                {"role": "system", "content": GOAL},
                {"role": "user", "content": "Assess the assigned application."},
            ],
            "calls": [],
            "result": None,
        },
        config={"recursion_limit": 2 * max_turns + 2},
    )["result"]
    return Assessment.model_validate(result)
