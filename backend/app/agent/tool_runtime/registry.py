from __future__ import annotations

from app.agent.tool_runtime.contracts import ToolSpec


TOOL_SPECS: dict[str, ToolSpec] = {
    "lookup_weather": ToolSpec(
        name="lookup_weather",
        version="1.0",
        description="获取指定地点的目标日期天气、体感和降水信息。",
        permission="weather.read",
        args_schema={
            "location": "string",
            "target_date": "YYYY-MM-DD|null",
        },
        purpose="获取目标日期天气",
        timeout_seconds=10.0,
    ),
    "search_wardrobe": ToolSpec(
        name="search_wardrobe",
        version="1.0",
        description="查询当前登录用户真实存在的衣物，不能跨用户读取。",
        permission="wardrobe.read.own",
        args_schema={
            "category": "string|null",
            "keyword": "string|null",
            "limit": "integer 1-50",
        },
        purpose="按类别或关键词查询当前用户衣橱",
        timeout_seconds=5.0,
    ),
    "retrieve_style_guidance": ToolSpec(
        name="retrieve_style_guidance",
        version="1.0",
        description="检索风格、叠穿、天气和选购知识，返回可引用的知识片段。",
        permission="knowledge.read",
        args_schema={
            "query": "string",
            "preferred_styles": "list[string]",
        },
        purpose="检索穿搭知识并提供引用依据",
        timeout_seconds=20.0,
    ),
    "get_user_context": ToolSpec(
        name="get_user_context",
        version="1.0",
        description="读取当前用户安全画像、显式风格和反馈学习权重。",
        permission="profile.read.safe",
        args_schema={},
        purpose="了解用户风格偏好和常用位置，不返回身体敏感数值",
        timeout_seconds=5.0,
    ),
    "get_recent_feedback": ToolSpec(
        name="get_recent_feedback",
        version="1.0",
        description="读取当前用户最近反馈，理解喜欢、拒绝或重新生成的风格信号。",
        permission="feedback.read.own",
        args_schema={"limit": "integer 1-20"},
        purpose="读取当前用户近期反馈信号",
        timeout_seconds=5.0,
    ),
    "list_favorite_outfits": ToolSpec(
        name="list_favorite_outfits",
        version="1.0",
        description="列出当前用户收藏搭配的精简摘要。",
        permission="favorites.read.own",
        args_schema={"limit": "integer 1-20"},
        purpose="读取收藏搭配作为风格参考",
        timeout_seconds=5.0,
    ),
    "get_recommendation_history": ToolSpec(
        name="get_recommendation_history",
        version="1.0",
        description="读取当前用户近期推荐任务的精简历史。",
        permission="recommendations.read.own",
        args_schema={"limit": "integer 1-10"},
        purpose="避免重复推荐并响应用户的换一套请求",
        timeout_seconds=5.0,
    ),
    "check_outfit_constraints": ToolSpec(
        name="check_outfit_constraints",
        version="1.0",
        description="校验一组当前用户衣物 ID 是否满足温度、雨天和必需层位约束。",
        permission="wardrobe.read.own",
        args_schema={
            "item_ids": "list[integer]",
            "required_slots": "list[string]|null",
            "location": "string",
            "target_date": "YYYY-MM-DD|null",
        },
        purpose="在不修改数据的前提下检查候选搭配硬约束",
        timeout_seconds=15.0,
    ),
    "save_outfit_to_favorites": ToolSpec(
        name="save_outfit_to_favorites",
        version="1.0",
        description="保存用户明确确认的搭配到收藏。必须 confirmed=true。",
        permission="favorites.write.own",
        args_schema={
            "outfit_id": "string",
            "name": "string",
            "outfit": "object",
            "confirmed": "boolean",
        },
        purpose="仅在用户明确确认后保存收藏",
        side_effect=True,
        idempotent=True,
        requires_confirmation=True,
        planner_visible=False,
        timeout_seconds=5.0,
    ),
}


def planner_tool_schemas() -> dict[str, dict]:
    return {
        name: spec.to_planner_dict()
        for name, spec in TOOL_SPECS.items()
        if spec.planner_visible
    }


def planner_tool_names() -> set[str]:
    return {
        name
        for name, spec in TOOL_SPECS.items()
        if spec.planner_visible
    }


def get_tool_spec(name: str) -> ToolSpec | None:
    return TOOL_SPECS.get(name)
