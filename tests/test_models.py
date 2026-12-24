"""The real provider packages, talking to a server on this machine that plays the provider."""
import importlib.util
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from leanagent.models import Claude, OpenAI, choose

TOOLS = [{"name": "find", "description": "Search.", "input_schema": {
    "type": "object", "properties": {"words": {"type": "string"}}, "required": ["words"]}}]


class Provider(unittest.TestCase):
    def serve(self, *answers):
        answers, self.seen = list(answers), []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(handler):
                size = int(handler.headers["content-length"])
                self.seen.append(json.loads(handler.rfile.read(size)))
                body = json.dumps(answers.pop(0)).encode()
                handler.send_response(200)
                handler.send_header("content-type", "application/json")
                handler.send_header("content-length", str(len(body)))
                handler.end_headers()
                handler.wfile.write(body)

            def log_message(self, *_):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.answers = answers
        return f"http://127.0.0.1:{server.server_port}"

    def goes_on_the_same(self, model, reply, results, answer):
        """A conversation put back from the record sends exactly what the first one sent second."""
        self.answers.append(answer)
        again = model.start("Rules", TOOLS)
        self.assertEqual(again.recall("Look", json.loads(json.dumps(reply.raw))), reply)
        self.assertEqual(again.answer(json.loads(json.dumps(results))).text, "Found it.")
        self.assertEqual(self.seen[-1], self.seen[1])

    @unittest.skipUnless(importlib.util.find_spec("anthropic"), "needs the anthropic package")
    def test_claude(self):
        import anthropic

        def message(stop, *content):
            return {"id": "m", "type": "message", "role": "assistant", "model": "test",
                    "content": list(content), "stop_reason": stop, "stop_sequence": None,
                    "usage": {"input_tokens": 5, "output_tokens": 2, "cache_read_input_tokens": 3}}
        thinking = {"type": "thinking", "thinking": "", "signature": "signed"}
        use = {"type": "tool_use", "id": "t1", "name": "find", "input": {"words": "plan"}}
        url = self.serve(message("tool_use", thinking, use),
                         message("end_turn", {"type": "text", "text": "Found it."}),
                         message("max_tokens", use))
        client = anthropic.Anthropic(api_key="made-up", base_url=url, max_retries=0)
        talk = Claude("test", "low", client).start("Rules", TOOLS)

        reply = talk.say("Look")
        self.assertEqual([(c.id, c.name, c.arguments) for c in reply.calls],
                         [("t1", "find", {"words": "plan"})])
        self.assertEqual((reply.stopped, reply.tokens), ("", 10))
        json.dumps(reply.raw)
        self.assertEqual(talk.answer([("t1", "#1 plan")]).text, "Found it.")
        self.assertEqual(talk.say("More").stopped, "stopped: max_tokens")

        self.goes_on_the_same(Claude("test", "low", client), reply, [("t1", "#1 plan")],
                              message("end_turn", {"type": "text", "text": "Found it."}))
        first, second, *_ = self.seen
        self.assertEqual((first["system"], first["tools"], first["output_config"]),
                         ("Rules", TOOLS, {"effort": "low"}))
        self.assertEqual(second["messages"][0], first["messages"][0])
        kept = second["messages"][1]["content"]
        self.assertEqual((kept[0]["signature"], kept[1]["id"]), ("signed", "t1"))
        self.assertEqual(second["messages"][2]["content"],
                         [{"type": "tool_result", "tool_use_id": "t1", "content": "#1 plan"}])

    @unittest.skipUnless(importlib.util.find_spec("openai"), "needs the openai package")
    def test_openai(self):
        import openai

        def response(*output, status="completed", why=None):
            return {"id": "r", "object": "response", "created_at": 0, "model": "test",
                    "status": status, "incomplete_details": why and {"reason": why},
                    "output": list(output), "parallel_tool_calls": True, "tool_choice": "auto",
                    "tools": [], "usage": {
                        "input_tokens": 5, "output_tokens": 2, "total_tokens": 7,
                        "input_tokens_details": {"cached_tokens": 0},
                        "output_tokens_details": {"reasoning_tokens": 0}}}

        def said(part):
            return {"type": "message", "id": "a", "role": "assistant", "status": "completed",
                    "content": [part]}
        reasoning = {"type": "reasoning", "id": "x", "summary": [], "encrypted_content": "sealed"}
        use = {"type": "function_call", "id": "f", "call_id": "c1", "name": "find",
               "arguments": '{"words": "plan"}', "status": "completed"}
        url = self.serve(response(reasoning, use, {**use, "call_id": "c2", "arguments": "{oops"}),
                         response(said({"type": "output_text", "text": "Found it.", "annotations": []})),
                         response(status="incomplete", why="max_output_tokens"),
                         response(said({"type": "refusal", "refusal": "No."})))
        client = openai.OpenAI(api_key="made-up", base_url=url, max_retries=0)
        talk = OpenAI("test", "low", client).start("Rules", TOOLS)

        reply = talk.say("Look")
        self.assertEqual([(c.id, c.name, c.arguments) for c in reply.calls],
                         [("c1", "find", {"words": "plan"}), ("c2", "find", None)])
        self.assertEqual((reply.stopped, reply.tokens), ("", 7))
        json.dumps(reply.raw)
        self.assertEqual(talk.answer([("c1", "#1 plan"), ("c2", "Not done.")]).text, "Found it.")
        self.assertEqual(talk.say("More").stopped, "stopped: max_output_tokens")
        self.assertEqual(talk.say("More").stopped, "stopped: refusal")

        self.goes_on_the_same(OpenAI("test", "low", client), reply, [("c1", "#1 plan"), ("c2", "Not done.")],
                              response(said({"type": "output_text", "text": "Found it.", "annotations": []})))
        first, second, *_ = self.seen
        self.assertEqual((first["instructions"], first["store"], first["reasoning"]),
                         ("Rules", False, {"effort": "low"}))
        self.assertEqual(first["tools"][0]["parameters"], TOOLS[0]["input_schema"])
        self.assertEqual(second["input"][0], first["input"][0])
        self.assertEqual(second["input"][1]["encrypted_content"], "sealed")
        self.assertEqual(second["input"][4],
                         {"type": "function_call_output", "call_id": "c1", "output": "#1 plan"})

    def test_a_model_must_be_named_in_full(self):
        for name in ("claude", "claude:", "other:x", ""):
            with self.assertRaises(ValueError):
                choose(name)


if __name__ == "__main__":
    unittest.main()
