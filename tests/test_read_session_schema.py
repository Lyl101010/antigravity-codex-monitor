import asyncio
import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugin"))

import mcp_input
import server
import session_cursor
import session_peers
import session_query


def _find_empty_enums(node, path="$"):
    found = []
    if isinstance(node, dict):
        enum = node.get("enum")
        if isinstance(enum, list) and "" in enum:
            found.append(path)
        for k, v in node.items():
            found.extend(_find_empty_enums(v, f"{path}.{k}"))
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            found.extend(_find_empty_enums(item, f"{path}[{idx}]"))
    return found


class ReadSessionSchemaTests(unittest.TestCase):
    def test_all_model_tools_export_no_empty_enums_and_preserve_sdk_schema(self):
        orig_schemas = {
            name: copy.deepcopy(server.mcp._tool_manager.get_tool(name).parameters)
            for name in mcp_input.MODEL_TOOLS
        }
        tools_1 = asyncio.run(server.mcp.list_tools())
        tools_2 = asyncio.run(server.mcp.list_tools())
        by_name_1 = {t.name: getattr(t, "input_schema", None) or getattr(t, "inputSchema") for t in tools_1}
        by_name_2 = {t.name: getattr(t, "input_schema", None) or getattr(t, "inputSchema") for t in tools_2}

        for name in mcp_input.MODEL_TOOLS:
            self.assertIn(name, by_name_1)
            self.assertEqual(by_name_1[name], by_name_2[name], f"list_tools not idempotent for {name}")
            self.assertEqual([], _find_empty_enums(by_name_1[name]), f"Empty enum leaked in {name}")
            self.assertEqual(
                orig_schemas[name],
                server.mcp._tool_manager.get_tool(name).parameters,
                f"SDK schema mutated for {name}",
            )

        exec_prop = by_name_1["read_session"]["properties"]["executor"]
        self.assertEqual(exec_prop.get("type"), "string")
        self.assertEqual(exec_prop.get("enum"), ["antigravity", "codex", "dsh"])
        self.assertNotIn("anyOf", exec_prop)

    def test_strip_empty_enums_covers_required_nested_and_defs_without_mutation(self):
        raw = {
            "type": "object",
            "required": ["req_enum"],
            "properties": {
                "req_enum": {"type": "string", "enum": ["", "a", "b"], "default": ""},
                "only_empty": {"type": "string", "enum": [""], "default": ""},
                "nested": {
                    "type": "object",
                    "properties": {
                        "arr": {"type": "array", "items": {"type": "string", "enum": ["", "x"]}},
                        "tuple": {"type": "array", "prefixItems": [{"type": "string", "enum": ["", "y"]}]},
                    },
                },
            },
            "$defs": {
                "Sub": {"type": "string", "enum": ["", "ok"]},
            },
        }
        snapshot = copy.deepcopy(raw)
        cleaned = mcp_input.native_schema(raw, "dummy")
        self.assertEqual(raw, snapshot)
        self.assertEqual([], _find_empty_enums(cleaned))
        self.assertEqual(cleaned["properties"]["req_enum"]["enum"], ["a", "b"])
        self.assertNotIn("default", cleaned["properties"]["req_enum"])
        self.assertNotIn("enum", cleaned["properties"]["only_empty"])
        self.assertEqual(cleaned["properties"]["nested"]["properties"]["tuple"]["prefixItems"][0]["enum"], ["y"])
        self.assertEqual(cleaned["$defs"]["Sub"]["enum"], ["ok"])
        # Mutating exported schema must not alias original raw schema
        cleaned["properties"]["nested"]["properties"]["tuple"]["prefixItems"][0]["enum"].append("mutated")
        self.assertEqual(raw, snapshot)

    def test_worker_session_peers_schema_has_no_empty_enums(self):
        self.assertEqual([], _find_empty_enums(session_peers.TOOL["inputSchema"]))
        self.assertEqual(
            session_peers.TOOL["inputSchema"]["properties"]["executor"]["enum"],
            ["antigravity", "codex", "dsh"],
        )

    def test_session_query_options_and_digest_normalize_none_and_empty_executor(self):
        opts_omitted = session_query.options({})
        opts_none = session_query.options({"executor": None})
        opts_empty = session_query.options({"executor": ""})
        self.assertEqual(opts_omitted["executor"], "")
        self.assertEqual(opts_none, opts_omitted)
        self.assertEqual(opts_empty, opts_omitted)
        self.assertEqual(session_cursor.digest(opts_none), session_cursor.digest(opts_empty))
        self.assertEqual(session_query.options({"executor": "codex"})["executor"], "codex")
        with self.assertRaises(session_query.Refused):
            session_query.options({"executor": "invalid"})

    def test_validate_named_and_packed_accept_legacy_empty_and_none_for_read_session(self):
        schema = server.mcp._tool_manager.get_tool("read_session").parameters
        self.assertEqual(mcp_input.validate_named({"executor": ""}, schema, tool_name="read_session")["executor"], None)
        self.assertEqual(mcp_input.validate_named({"executor": None}, schema, tool_name="read_session")["executor"], None)
        self.assertEqual(mcp_input.validate_named({"executor": "dsh"}, schema, tool_name="read_session")["executor"], "dsh")
        packed = mcp_input.validated_fields({"Arguments": '{"executor": ""}'}, schema, tool_name="read_session")
        self.assertIsNone(packed["executor"])
        with self.assertRaises(ValueError):
            mcp_input.validate_named({"executor": "bogus"}, schema, tool_name="read_session")


if __name__ == "__main__":
    unittest.main()
