# backend/app/engine/llm_service.py
import json
import re
import uuid
import ast
from typing import Dict, List, Any, Optional
from dataclasses import dataclass

from app.db.redis import redis
from app.models.shared import UserMessage
from app.common.timezone import beijing_time_now
from app.engine.mcp_tools import mcp_call_tools
from app.engine.graph import TreeNode
from app.core.llm import ChatService
from app.core.logging import logger
from app.core.circuit_breaker import llm_service_circuit
from app.engine.utils import find_outermost_braces, replace_template
from app.engine.components import LLMClient


@dataclass
class VLMExecutionResult:
    status: str  # "completed", "paused", "failed"
    result: Optional[str] = None
    updates: Optional[Dict[str, Any]] = None  # global variable updates
    context_entry: Optional[Dict[str, Any]] = None
    new_image_urls: Optional[List[str]] = None
    supply_info: str = ""
    error: Optional[str] = None


class WorkflowLLMService:
    def __init__(self, task_id: str, chatflow_id: str):
        self.task_id = task_id
        self.chatflow_id = chatflow_id

    @staticmethod
    def _as_bool(value: Any) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return bool(value)

    @staticmethod
    def _normalize_required_keys(raw_required_keys: Any) -> List[str]:
        if raw_required_keys is None:
            return []
        if isinstance(raw_required_keys, str):
            key = raw_required_keys.strip()
            return [key] if key else []
        if isinstance(raw_required_keys, (list, tuple, set)):
            return [str(key).strip() for key in raw_required_keys if str(key).strip()]
        return []

    @staticmethod
    def _escape_control_chars_in_json_strings(raw: str) -> str:
        """Repair invalid JSON that contains raw control chars inside quoted strings."""
        out: list[str] = []
        in_str = False
        esc = False
        for ch in raw:
            if not in_str:
                out.append(ch)
                if ch == '"':
                    in_str = True
                continue

            if esc:
                out.append(ch)
                esc = False
                continue
            if ch == "\\":
                out.append(ch)
                esc = True
                continue
            if ch == '"':
                out.append(ch)
                in_str = False
                continue

            o = ord(ch)
            if ch == "\n":
                out.append("\\n")
            elif ch == "\r":
                out.append("\\r")
            elif ch == "\t":
                out.append("\\t")
            elif o < 0x20:
                out.append(f"\\u{o:04x}")
            else:
                out.append(ch)
        return "".join(out)

    @staticmethod
    def _try_parse_json_object(raw: str) -> Dict[str, Any]:
        candidate = (raw or "").strip()
        if not candidate:
            raise ValueError("Empty candidate")

        parse_errors: list[str] = []

        def _expect_dict(value: Any) -> Dict[str, Any]:
            if not isinstance(value, dict):
                raise ValueError("Expected a JSON object (dict)")
            return value

        try:
            return _expect_dict(json.loads(candidate))
        except Exception as exc:
            parse_errors.append(f"json.loads: {exc}")

        try:
            repaired = WorkflowLLMService._escape_control_chars_in_json_strings(
                candidate
            )
            repaired = re.sub(r",(\s*[}\]])", r"\1", repaired)
            return _expect_dict(json.loads(repaired))
        except Exception as exc:
            parse_errors.append(f"json.loads(repaired): {exc}")

        try:
            return _expect_dict(ast.literal_eval(candidate))
        except Exception as exc:
            parse_errors.append(f"literal_eval: {exc}")

        # Common LLM quasi-JSON variant: single quotes + JSON booleans/null.
        # Convert JSON literals to Python literals, then try literal_eval again.
        try:
            pythonish = re.sub(r"\btrue\b", "True", candidate, flags=re.IGNORECASE)
            pythonish = re.sub(r"\bfalse\b", "False", pythonish, flags=re.IGNORECASE)
            pythonish = re.sub(r"\bnull\b", "None", pythonish, flags=re.IGNORECASE)
            return _expect_dict(ast.literal_eval(pythonish))
        except Exception as exc:
            parse_errors.append(f"literal_eval(pythonish): {exc}")

        raise ValueError("; ".join(parse_errors))

    def _parse_json_objects_from_text(self, text: str) -> List[Dict[str, Any]]:
        parsed_objects: List[Dict[str, Any]] = []
        candidates: List[str] = []
        seen: set[str] = set()

        def _push_candidate(value: str) -> None:
            candidate = (value or "").strip()
            if not candidate or candidate in seen:
                return
            seen.add(candidate)
            candidates.append(candidate)

        text = text or ""
        stripped = text.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            _push_candidate(stripped)

        for fenced in re.findall(r"```(?:json)?\s*([\s\S]*?)```", text, flags=re.I):
            _push_candidate(fenced)

        for candidate in find_outermost_braces(text):
            _push_candidate(candidate)

        for candidate in candidates:
            try:
                try:
                    parsed = self._try_parse_json_object(candidate)
                except Exception:
                    repaired = self._escape_control_chars_in_json_strings(candidate)
                    repaired = re.sub(r",(\s*[}\]])", r"\1", repaired)
                    parsed = self._try_parse_json_object(repaired)
                parsed_objects.append(parsed)
            except Exception as e:
                logger.info(f"LLM:工作流{self.task_id}未解析到json输出：{e}")
        return parsed_objects

    @staticmethod
    def _resolve_templates_in_value(value: Any, variables: Dict[str, Any]) -> Any:
        """Recursively resolve {{var}} templates in dict/list/string values."""
        if isinstance(value, str):
            return replace_template(value, variables)
        if isinstance(value, list):
            return [
                WorkflowLLMService._resolve_templates_in_value(item, variables)
                for item in value
            ]
        if isinstance(value, dict):
            return {
                key: WorkflowLLMService._resolve_templates_in_value(item, variables)
                for key, item in value.items()
            }
        return value

    @staticmethod
    def _looks_like_provider_transport_error(text: str) -> bool:
        if not text:
            return False
        normalized = text.strip().lower()
        if not normalized:
            return False

        if "```llm_error" in normalized:
            return True

        known_config_errors = (
            "badrequesterror",
            "invalid api parameter",
            "zaiexception",
            "error code: 400",
            "status code: 400",
        )
        if any(term in normalized for term in known_config_errors):
            return False

        known_transport_terms = (
            "error code: 429",
            "status code: 429",
            "too many requests",
            "rate limit",
            "connection refused",
            "failed to connect",
            "connection error",
            "connection reset",
            "max retries exceeded",
            "name resolution",
            "service unavailable",
            "temporarily unavailable",
            "litellm unavailable",
            "litellm is unavailable",
            "no healthy deployment",
            "apiconnectionerror",
        )
        known_error_headers = (
            "⚠️ **configuration error",
            "⚠️ **error occurred during initialization",
            "⚠️ **error occurred",
        )
        has_transport_term = any(term in normalized for term in known_transport_terms)
        has_error_header = any(header in normalized for header in known_error_headers)

        # Exclude workflow-generated error markers (ChatService error responses)
        # These contain "⚠️ **error occurred" which is NOT a transport error
        has_workflow_error_marker = "⚠️ **error occurred" in normalized

        return has_transport_term and (
            has_error_header
            or ("error" in normalized and not has_workflow_error_marker)
        )

    async def _send_ai_chunk_event(
        self, node_id: str, message_id: str, chunk: str, tool: str = ""
    ):
        if tool:
            message_type = tool
        else:
            message_type = "ai_chunk"
        redis_conn: Any = await redis.get_task_connection()
        event_data = {
            "type": message_type,
            "node_id": node_id,
            "message_id": message_id,
            "data": chunk,
            "create_time": str(beijing_time_now()),
        }
        await redis_conn.xadd(f"workflow:events:{self.task_id}", event_data)

    @llm_service_circuit
    async def _llm_call_with_circuit_breaker(
        self,
        user_message_content,
        model_config: dict,
        message_id: str,
        system_prompt: str,
        save_to_db: bool,
        user_image_urls: list,
        supply_info: str = "",
        quote_variables: Optional[dict] = None,
    ):
        """
        LLM call wrapped with circuit breaker protection.
        This method is decorated with @llm_service_circuit for fault tolerance.
        """
        # Extract model name to determine timeout
        model_name = model_config.get("model_name", "")
        timeout = LLMClient.get_provider_timeout(model_name)

        logger.info(
            f"Workflow LLM call: model={model_name}, timeout={timeout}s, "
            f"node={message_id}"
        )

        # Create and return the stream generator
        return ChatService.create_chat_stream(
            user_message_content=user_message_content,
            model_config=model_config,
            message_id=message_id,
            system_prompt=system_prompt,
            save_to_db=save_to_db,
            user_image_urls=user_image_urls,
            supply_info=supply_info,
            quote_variables=quote_variables or {},
            is_workflow=True,
        )

    async def _llm_call_with_retry(
        self,
        user_message_content,
        model_config: dict,
        message_id: str,
        system_prompt: str,
        save_to_db: bool,
        user_image_urls: list,
        supply_info: str = "",
        quote_variables: Optional[dict] = None,
    ):
        """
        LLM call with both circuit breaker and retry logic.
        Combines fault tolerance with exponential backoff for transient failures.
        """

        async def _do_call():
            return await self._llm_call_with_circuit_breaker(
                user_message_content=user_message_content,
                model_config=model_config,
                message_id=message_id,
                system_prompt=system_prompt,
                save_to_db=save_to_db,
                user_image_urls=user_image_urls,
                supply_info=supply_info,
                quote_variables=quote_variables,
            )

        return await LLMClient.retry_with_backoff(_do_call, max_retries=3)

    async def _attempt_json_repair_with_llm(
        self,
        *,
        node: TreeNode,
        model_config: Dict[str, Any],
        required_keys: List[str],
        raw_text: str,
        user_image_urls: List[str],
    ) -> Optional[Dict[str, Any]]:
        # Keep repair payload bounded to reduce latency/cost.
        repair_input = (raw_text or "").strip()
        if not repair_input:
            return None
        if len(repair_input) > 12000:
            repair_input = repair_input[:12000]

        repair_message_id = str(uuid.uuid4())
        required_keys_hint = json.dumps(required_keys, ensure_ascii=False)
        repair_prompt = (
            "You are a strict JSON repair engine.\n"
            "Convert the user's content into exactly one valid JSON object.\n"
            "Rules:\n"
            "- Output ONLY JSON (no markdown, no prose)\n"
            "- Use double quotes for all keys and string values\n"
            "- No trailing commas\n"
            f"- Ensure these top-level keys exist: {required_keys_hint}\n"
            '- If a key is missing, include it with a safe empty value ([], {}, "unknown", or null)\n'
        )

        # Reuse original model but force deterministic decoding for repair.
        repair_model_config = dict(model_config or {})
        repair_model_config["temperature"] = 0

        repair_user_message = UserMessage(
            conversation_id=self.chatflow_id,
            parent_id="",
            user_message=repair_input,
            temp_db_id="",
        )

        try:
            repair_stream = await self._llm_call_with_retry(
                user_message_content=repair_user_message,
                model_config=repair_model_config,
                message_id=repair_message_id,
                system_prompt=repair_prompt,
                save_to_db=False,
                user_image_urls=user_image_urls or [],
                quote_variables={},
            )
            repair_chunks: List[Dict[str, Any]] = []
            async for chunk in repair_stream:
                repair_chunks.append(json.loads(chunk))

            repaired_text = "".join(
                chunk.get("data", "")
                for chunk in repair_chunks
                if chunk.get("type") == "text"
            )
            repaired_objects = self._parse_json_objects_from_text(repaired_text)
            if not repaired_objects:
                logger.warning(
                    "LLM strict JSON repair failed to produce parseable JSON | "
                    f"task={self.task_id} node={node.node_id}"
                )
                return None
            logger.info(
                "LLM strict JSON repair succeeded | "
                f"task={self.task_id} node={node.node_id}"
            )
            return repaired_objects[-1]
        except Exception as exc:
            logger.warning(
                "LLM strict JSON repair exception | "
                f"task={self.task_id} node={node.node_id} error={exc}"
            )
            return None

    async def execute_vlm_node(
        self,
        node: TreeNode,
        global_variables: Dict[str, Any],
        user_message: str,
        temp_db_id: str,
        parent_id: str,
        user_image_urls: List[str],
        current_supply_info: str = "",
        use_chat_history_parent_id: str = "",
    ) -> VLMExecutionResult:
        supply_info = ""
        message_id = str(uuid.uuid4())

        # Capture vlm_input based on flow
        vlm_input = ""
        actual_temp_db_id = ""

        try:
            if node.data["isChatflowInput"]:
                if node.input_skip:
                    node.input_skip = False
                    vlm_input = user_message
                    actual_temp_db_id = temp_db_id
                else:
                    return VLMExecutionResult(status="paused")
            else:
                vlm_input = node.data.get("vlmInput", "")
                actual_temp_db_id = ""

            vlm_input = replace_template(vlm_input, global_variables)
            system_prompt = replace_template(node.data["prompt"], global_variables)
            model_config = self._resolve_templates_in_value(
                node.data.get("modelConfig", {}), global_variables
            )
            if not isinstance(model_config, dict):
                model_config = {}

            ##### mcp section #####
            mcp_tools_for_call = {}
            mcp_servers: dict = node.data.get("mcpUse", {})
            if mcp_servers:
                load_ai_messgae = json.dumps(
                    {
                        "type": "text",
                        "data": "#### Starting MCP call, LLM is selecting tools...  \n",
                        "message_id": message_id,
                    }
                )
                await self._send_ai_chunk_event(
                    node.node_id, message_id, load_ai_messgae, "mcp"
                )
                logger.info(f"MCP:工作流{self.task_id}开始mcp调用")
                for mcp_server_name, mcp_server_tools in mcp_servers.items():
                    mcp_server_url = mcp_server_tools.get("mcpServerUrl")
                    mcp_tools = mcp_server_tools.get("mcpTools")
                    # Store per-server config to use with each tool
                    server_headers = mcp_server_tools.get("headers", None)
                    server_timeout = mcp_server_tools.get("timeout", 5)
                    server_sse_read_timeout = mcp_server_tools.get(
                        "sseReadTimeout", 60 * 5
                    )
                    for mcp_tool in mcp_tools:
                        mcp_tool["url"] = mcp_server_url
                        # Store server config per-tool to fix multi-server bug
                        mcp_tool["_server_headers"] = server_headers
                        mcp_tool["_server_timeout"] = server_timeout
                        mcp_tool["_server_sse_read_timeout"] = server_sse_read_timeout
                        mcp_tools_for_call[mcp_tool["name"]] = mcp_tool
                mcp_prompt = f"""
You are an expert in selecting function calls. Please choose the most appropriate function call based on the user's question and provide the required parameters. Output in JSON format: {{"function_name": function name, "params": parameters}}. Do not include any other content. If the user's question is unrelated to functions, output {{"function_name":""}}.
Here is the JSON function list: {json.dumps(mcp_tools_for_call)}"""
                mcp_user_message = UserMessage(
                    conversation_id=self.chatflow_id,
                    parent_id="",
                    user_message=vlm_input,
                    temp_db_id=actual_temp_db_id,
                )
                # 获取流式生成器（使用带熔断和重试的LLM调用）
                mcp_stream_generator = await self._llm_call_with_retry(
                    user_message_content=mcp_user_message,
                    model_config=model_config,
                    message_id=message_id,
                    system_prompt=mcp_prompt,
                    save_to_db=False,
                    user_image_urls=[],
                    quote_variables=global_variables,
                )
                mcp_full_response = []
                mcp_chunks = []
                async for chunk in mcp_stream_generator:
                    await self._send_ai_chunk_event(
                        node.node_id, message_id, chunk, "mcp"
                    )
                    mcp_chunks.append(json.loads(chunk))
                for chunk in mcp_chunks:
                    if chunk.get("type") == "text":
                        mcp_full_response.append(chunk.get("data"))
                mcp_full_response_json = "".join(mcp_full_response)
                mcp_outermost_braces_string_list = find_outermost_braces(
                    mcp_full_response_json
                )
                try:
                    mcp_outermost_braces_string = mcp_outermost_braces_string_list[-1]
                    mcp_outermost_braces_dict = json.loads(mcp_outermost_braces_string)
                    function_name = mcp_outermost_braces_dict.get("function_name")
                    if function_name:
                        params = mcp_outermost_braces_dict.get("params")
                        try:
                            tool_config = mcp_tools_for_call[function_name]
                            result = await mcp_call_tools(
                                tool_config["url"],
                                function_name,
                                params,
                                headers=tool_config.get("_server_headers"),
                                timeout=tool_config.get("_server_timeout", 5),
                                sse_read_timeout=tool_config.get(
                                    "_server_sse_read_timeout", 60 * 5
                                ),
                            )
                            supply_info = f"\nPlease answer the question based on these results: {result}"
                            logger.info("MCP:工作流{self.task_id}mcp调用成功")
                            load_ai_messgae = json.dumps(
                                {
                                    "type": "text",
                                    "data": f"  \n#### MCP call succeeded, returned result:  \n{result}  \n",
                                    "message_id": message_id,
                                }
                            )
                            await self._send_ai_chunk_event(
                                node.node_id, message_id, load_ai_messgae, "mcp"
                            )
                        except Exception as e:
                            load_ai_messgae = json.dumps(
                                {
                                    "type": "text",
                                    "data": f"  \n#### MCP call for function {function_name} with parameters: {params} failed  \n",
                                    "message_id": message_id,
                                }
                            )
                            await self._send_ai_chunk_event(
                                node.node_id, message_id, load_ai_messgae, "mcp"
                            )
                            logger.error(
                                f"MCP:工作流{self.task_id}函数{function_name},参数：{params}的MCP调用失败：{e}"
                            )
                    else:
                        load_ai_messgae = json.dumps(
                            {
                                "type": "text",
                                "data": "  \n#### No suitable MCP call tool found.  \n",
                                "message_id": message_id,
                            }
                        )
                        await self._send_ai_chunk_event(
                            node.node_id, message_id, load_ai_messgae, "mcp"
                        )
                        logger.info(
                            f"MCP:工作流{self.task_id}未找到合适的MCP调用工具。"
                        )
                except Exception as e:
                    load_ai_messgae = json.dumps(
                        {
                            "type": "text",
                            "data": "  \n#### No valid JSON output parsed, please optimize the backend MCP prompt.  \n",
                            "message_id": message_id,
                        }
                    )
                    await self._send_ai_chunk_event(
                        node.node_id, message_id, load_ai_messgae, "mcp"
                    )
                    logger.info(
                        f"MCP:工作流{self.task_id}的MCP调用未解析到json输出：{e}"
                    )
            ##### mcp section #####

            load_ai_messgae = json.dumps(
                {"type": "text", "data": "", "message_id": message_id}
            )
            await self._send_ai_chunk_event(node.node_id, message_id, load_ai_messgae)
            user_message_obj = UserMessage(
                conversation_id=self.chatflow_id,
                parent_id=use_chat_history_parent_id,
                user_message=vlm_input,
                temp_db_id=actual_temp_db_id,
            )

            # Use supply_info if updated by MCP, otherwise use passed in
            final_supply_info = supply_info if supply_info else current_supply_info

            # 获取流式生成器（使用带熔断和重试的LLM调用）
            stream_generator = await self._llm_call_with_retry(
                user_message_content=user_message_obj,
                model_config=model_config,
                message_id=message_id,
                system_prompt=system_prompt,
                save_to_db=True if node.data["isChatflowOutput"] else False,
                user_image_urls=user_image_urls,
                supply_info=final_supply_info,
                quote_variables=global_variables,
            )
            full_response = []
            chunks = []
            new_image_urls = []

            async for chunk in stream_generator:
                # 发送每个数据块到Redis
                await self._send_ai_chunk_event(node.node_id, message_id, chunk)
                chunks.append(json.loads(chunk))

            for chunk in chunks:
                if chunk.get("type") == "text":
                    full_response.append(chunk.get("data"))
                if chunk.get("type") == "user_images":
                    if node.data["isChatflowInput"]:
                        new_image_urls = chunk.get("data")

            full_response_json = "".join(full_response)
            if not full_response_json.strip():
                logger.warning(
                    "Empty LLM output detected, retrying node generation once | "
                    f"task={self.task_id} node={node.node_id}"
                )
                retry_stream_generator = await self._llm_call_with_retry(
                    user_message_content=user_message_obj,
                    model_config=model_config,
                    message_id=message_id,
                    system_prompt=system_prompt,
                    save_to_db=True if node.data["isChatflowOutput"] else False,
                    user_image_urls=user_image_urls,
                    supply_info=final_supply_info,
                    quote_variables=global_variables,
                )
                full_response = []
                chunks = []
                new_image_urls = []
                async for chunk in retry_stream_generator:
                    await self._send_ai_chunk_event(node.node_id, message_id, chunk)
                    chunks.append(json.loads(chunk))

                for chunk in chunks:
                    if chunk.get("type") == "text":
                        full_response.append(chunk.get("data"))
                    if chunk.get("type") == "user_images":
                        if node.data["isChatflowInput"]:
                            new_image_urls = chunk.get("data")
                full_response_json = "".join(full_response)
                if not full_response_json.strip():
                    return VLMExecutionResult(
                        status="failed",
                        error=(
                            f"{node.node_id}:节点{node.data['name']}: "
                            "empty model output after retry"
                        ),
                    )

            if self._looks_like_provider_transport_error(full_response_json):
                logger.warning(
                    "Provider/transport payload detected in model output, retrying once | "
                    f"task={self.task_id} node={node.node_id}"
                )
                retry_stream_generator = await self._llm_call_with_retry(
                    user_message_content=user_message_obj,
                    model_config=model_config,
                    message_id=message_id,
                    system_prompt=system_prompt,
                    save_to_db=True if node.data["isChatflowOutput"] else False,
                    user_image_urls=user_image_urls,
                    supply_info=final_supply_info,
                    quote_variables=global_variables,
                )
                full_response = []
                chunks = []
                new_image_urls = []
                async for chunk in retry_stream_generator:
                    await self._send_ai_chunk_event(node.node_id, message_id, chunk)
                    chunks.append(json.loads(chunk))

                for chunk in chunks:
                    if chunk.get("type") == "text":
                        full_response.append(chunk.get("data"))
                    if chunk.get("type") == "user_images":
                        if node.data["isChatflowInput"]:
                            new_image_urls = chunk.get("data")
                full_response_json = "".join(full_response)
                if self._looks_like_provider_transport_error(full_response_json):
                    return VLMExecutionResult(
                        status="failed",
                        error=(
                            f"{node.node_id}:节点{node.data['name']}: "
                            "LLM provider/transport failure payload detected after retry"
                        ),
                    )

            parsed_json_objects = self._parse_json_objects_from_text(full_response_json)

            strict_json_required = self._as_bool(node.data.get("require_json_object"))
            if strict_json_required:
                required_keys = self._normalize_required_keys(
                    node.data.get("required_keys")
                )

                strict_obj: Optional[Dict[str, Any]] = (
                    parsed_json_objects[-1] if parsed_json_objects else None
                )
                if strict_obj is None:
                    strict_obj = await self._attempt_json_repair_with_llm(
                        node=node,
                        model_config=model_config,
                        required_keys=required_keys,
                        raw_text=full_response_json,
                        user_image_urls=user_image_urls,
                    )
                    if strict_obj is not None:
                        parsed_json_objects.append(strict_obj)

                if strict_obj is None:
                    return VLMExecutionResult(
                        status="failed",
                        error=(
                            f"{node.node_id}:节点{node.data['name']}: "
                            "strict JSON contract violation: no valid JSON object found in model output"
                        ),
                    )

                missing_keys = [k for k in required_keys if k not in strict_obj]
                if missing_keys:
                    # One more repair pass with explicit key requirement.
                    repaired_with_keys = await self._attempt_json_repair_with_llm(
                        node=node,
                        model_config=model_config,
                        required_keys=required_keys,
                        raw_text=full_response_json,
                        user_image_urls=user_image_urls,
                    )
                    if repaired_with_keys is not None:
                        strict_obj = repaired_with_keys
                        parsed_json_objects.append(strict_obj)
                        missing_keys = [k for k in required_keys if k not in strict_obj]

                if missing_keys:
                    return VLMExecutionResult(
                        status="failed",
                        error=(
                            f"{node.node_id}:节点{node.data['name']}: "
                            f"strict JSON contract violation: missing required keys {missing_keys}"
                        ),
                    )

            # Handle variable updates
            variable_updates = {}
            for parsed_obj in parsed_json_objects:
                for k, v in parsed_obj.items():
                    if k in global_variables:
                        # Store raw JSON-parsed values (str/list/dict/number/bool/None).
                        # Using repr() here makes strings double-escaped (e.g. "\\n") and wrapped in quotes,
                        # which breaks downstream code nodes that expect real JSON / markdown fences.
                        variable_updates[k] = v

            if node.data.get("chatflowOutputVariable"):
                if self._looks_like_provider_transport_error(full_response_json):
                    return VLMExecutionResult(
                        status="failed",
                        error=(
                            f"{node.node_id}:节点{node.data['name']}: "
                            "LLM provider/transport failure payload detected; refusing to write chatflowOutputVariable"
                        ),
                    )
                # Same rationale: keep the plain text, don't repr() it (repr adds quotes + escapes).
                variable_updates[node.data["chatflowOutputVariable"]] = "".join(
                    full_response
                )

            return VLMExecutionResult(
                status="completed",
                result="Message generated!",
                updates=variable_updates,
                context_entry={"result": "Message generated!"},
                new_image_urls=new_image_urls if new_image_urls else None,
                supply_info=supply_info,
            )

        except Exception as e:
            # 错误处理
            return VLMExecutionResult(
                status="failed",
                error=f"{node.node_id}:节点{node.data['name']}: {str(e)}",
            )
