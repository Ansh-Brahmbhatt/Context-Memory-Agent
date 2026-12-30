from app.agents.supervisor import _fallback_plan, _parse_plan


def test_fallback_routes_explicit_memory_instruction_to_memory_manager():
    plan = _fallback_plan("Remember that I prefer concise explanations.")

    assert plan["action"] == "chat"
    assert plan["should_store"] is True
    assert plan["should_retrieve"] is False


def test_fallback_routes_memory_library_listing_to_admin_agent():
    plan = _fallback_plan("Show all my saved memories")

    assert plan["action"] == "list_memories"
    assert plan["should_retrieve"] is False
    assert plan["should_store"] is False


def test_fallback_routes_forget_request_to_safe_archive_flow():
    plan = _fallback_plan("Forget my old job information")

    assert plan["action"] == "archive_request"
    assert "old job information" in plan["admin_query"]
    assert plan["should_store"] is False


def test_fallback_does_not_store_an_ordinary_question():
    plan = _fallback_plan("What is semantic retrieval?")

    assert plan["action"] == "chat"
    assert plan["should_store"] is False


def test_supervisor_plan_parser_validates_action_and_normalises_fields():
    plan = _parse_plan(
        '{"action":"list_memories","should_retrieve":false,'
        '"should_store":true,"admin_query":"","reason":"list request"}'
    )

    assert plan == {
        "action": "list_memories",
        "should_retrieve": False,
        "should_store": True,
        "admin_query": "",
        "reason": "list request",
    }


def test_supervisor_plan_parser_falls_back_to_chat_for_unknown_action():
    plan = _parse_plan('{"action":"run_shell","should_retrieve":true}')
    assert plan["action"] == "chat"
