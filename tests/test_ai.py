"""No inference server or cloud account is used by these tests."""
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from kadrflow import ai, assistant, db, pipeline, settings


class AIConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / "ai.json"
        self.patch = mock.patch.object(ai, "FILE", self.file)
        self.patch.start(); self.addCleanup(self.patch.stop)
        self.keys = {}
        import keyring
        for name, effect in (("get_password", lambda service, account: self.keys.get(account)),
                             ("set_password", lambda service, account, key: self.keys.__setitem__(account, key))):
            patch = mock.patch.object(keyring, name, side_effect=effect)
            patch.start(); self.addCleanup(patch.stop)
        patch = mock.patch.dict(os.environ, {}, clear=False)
        patch.start(); self.addCleanup(patch.stop)
        os.environ.pop("KADRFLOW_AI_KEY", None)

    def test_disabled_by_default_never_calls_server(self):
        with mock.patch.object(ai, "_request") as request:
            with self.assertRaises(ai.AIError): ai.complete("system", "user")
            request.assert_not_called()

    def test_keys_are_isolated_by_provider_and_address(self):
        first = ai.save({"provider": "openai", "base_url": "https://api.openai.com/v1", "key": "secret-one"})
        self.assertTrue(first["has_key"])
        self.assertNotIn("secret-one", self.file.read_text())
        self.assertNotIn("secret-one", json.dumps(first))
        ai.save({"provider": "custom", "base_url": "https://other.example/v1", "key": "secret-two"})
        ai.save({"provider": "openai"})
        self.assertEqual(ai._key(ai.config()), "secret-one")
        ai.save({"provider": "custom", "base_url": "https://third.example/v1"})
        self.assertEqual(ai._key(ai.config()), "")

    def test_unsafe_cloud_urls_rejected(self):
        for url in ("http://remote.example/v1", "https://user:pass@example.com", "file:///tmp/api", "https://example.com?key=secret"):
            with self.subTest(url=url), self.assertRaises(ai.AIError): ai.validate_url(url)
        self.assertEqual(ai.validate_url("http://127.0.0.1:1234/v1/"), "http://127.0.0.1:1234/v1")

    def test_bad_vault_fails_without_plaintext_fallback(self):
        with mock.patch("keyring.set_password", side_effect=RuntimeError("denied")):
            with self.assertRaises(ai.AIError):
                ai.save({"provider": "openai", "base_url": "https://api.openai.com/v1", "key": "secret"})
        self.assertFalse(self.file.exists())

    def test_malformed_config_can_be_repaired_in_settings(self):
        for data in ([], {"provider": []}, {"providers": []},
                     {"providers": {"local": []}},
                     {"providers": {"local": {"base_url": [], "model": 17}}}):
            with self.subTest(data=data):
                self.file.write_text(json.dumps(data), encoding="utf-8")
                self.assertEqual(ai.config()["provider"], "local")
                repaired = ai.save({"provider": "local", "model": "my-model"})
                self.assertEqual(repaired["model"], "my-model")


class LocalProtocolTest(unittest.TestCase):
    def test_models_and_chat_use_openai_compatible_protocol(self):
        received = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_GET(self):
                self.respond({"data": [{"id": "test-local-model"}]})
            def do_POST(self):
                received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.respond({"choices": [{"message": {"content": "Готово"}}]})
            def respond(self, value):
                raw = json.dumps(value).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers(); self.wfile.write(raw)
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            conf = {"enabled": True, "provider": "local", "model": "test-local-model",
                    "base_url": f"http://127.0.0.1:{server.server_port}/v1"}
            with mock.patch.object(ai, "config", return_value=conf), mock.patch.object(ai, "_key", return_value=""):
                self.assertEqual(ai.models(), ["test-local-model"])
                self.assertEqual(ai.complete("system", "user"), "Готово")
            self.assertEqual(received[0]["model"], "test-local-model")
            self.assertEqual(received[0]["messages"][1]["content"], "user")
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=3)


class AIPlanTest(unittest.TestCase):
    def setUp(self):
        self.opts = pipeline.normalize_options({"count": 2, "min_dur": 10, "max_dur": 30})
        self.segments = [{"start": 0, "end": 100, "text": "речь", "words": [
            {"start": t, "end": t + 0.5, "word": str(t)} for t in range(100)]}]

    def test_rejects_nan_short_outside_and_overlapping_moments(self):
        items = [{"start": float("nan"), "end": 30}, {"start": 2, "end": 3},
                 {"start": 120, "end": 140}, {"start": 0, "end": 20},
                 {"start": 10, "end": 25}, {"start": 40, "end": 60}]
        result = ai.validate_moments(items, self.segments, 100, self.opts)
        self.assertEqual([(c["start"], c["end"]) for c in result], [(0, 20), (40, 60)])
        self.assertTrue(all(c["words"] for c in result))

    def test_invalid_model_output_uses_regular_analysis(self):
        with mock.patch.object(ai, "plan", side_effect=ai.AIError("bad JSON")), \
             mock.patch.object(pipeline.db, "merge_meta") as meta, \
             mock.patch.object(pipeline.analyze, "find_segments", return_value=["fallback"]) as fallback:
            result = pipeline._find_moments("project", self.segments, Path("unused"), 100,
                                           self.opts | {"ai_enabled": True})
        self.assertEqual(result, ["fallback"])
        self.assertEqual(meta.call_args.args[1]["ai_error"], "bad JSON")
        fallback.assert_called_once()

    def test_plan_validates_json_and_returns_subtitle_words(self):
        with mock.patch.object(ai, "complete", return_value='```json\n{"clips":[{"start":0,"end":20,"title":"Title"}]}\n```'):
            result = ai.plan(self.segments, 100, self.opts)
        self.assertEqual(result[0]["title"], "Title")
        self.assertEqual(result[0]["words"][0]["start"], 0)

    def test_empty_plan_is_error(self):
        with self.assertRaises(ai.AIError): ai.validate_moments([], self.segments, 100, self.opts)


class AssistantActionsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for module, attribute, value in ((db, "DB_PATH", Path(self.tmp.name) / "db.sqlite"),
                                         (settings, "SETTINGS_FILE", Path(self.tmp.name) / "settings.json")):
            patch = mock.patch.object(module, attribute, value)
            patch.start(); self.addCleanup(patch.stop)
        db.init_db()
        self.project = db.create_project("https://example.com", pipeline.normalize_options({}))
        assistant._UNDO.clear()

    def test_unknown_tools_and_secret_changes_are_rejected(self):
        for action in ({"type": "shell", "values": {"cmd": "anything"}},
                       {"type": "set_settings", "values": {"ai_key": "anything"}},
                       {"type": "update_project", "project_id": self.project["id"], "values": {"source": "file"}}):
            with self.assertRaises(ValueError): assistant.validate_action(action)

    def test_project_action_and_undo(self):
        pid = self.project["id"]
        result = assistant.apply(assistant.ApplyIn(actions=[{"type": "update_project", "project_id": pid,
                                                            "values": {"cut_pauses": True}}]))
        self.assertTrue(result["results"][0]["ok"])
        self.assertTrue(db.get_project(pid)["options"]["cut_pauses"])
        assistant.undo(assistant.UndoIn(token=result["undo_token"]))
        self.assertFalse(db.get_project(pid)["options"]["cut_pauses"])

    def test_undo_does_not_overwrite_newer_manual_changes(self):
        pid = self.project["id"]
        result = assistant.apply(assistant.ApplyIn(actions=[{"type": "update_project", "project_id": pid,
                                                            "values": {"cut_pauses": True}}]))
        db.update_project(pid, options=pipeline.normalize_options({"aspect": "1:1"}))
        from fastapi import HTTPException
        with self.assertRaises(HTTPException): assistant.undo(assistant.UndoIn(token=result["undo_token"]))
        self.assertEqual(db.get_project(pid)["options"]["aspect"], "1:1")

    def test_local_commands_work_without_network(self):
        result = assistant.local_reply("вырежи паузы и поставь 1:1", self.project["id"])
        self.assertEqual(len(result["actions"]), 1)
        self.assertEqual(result["actions"][0]["values"], {"cut_pauses": True, "aspect": "1:1"})
        self.assertEqual(result["engine"], "local-rules")

    def test_start_cut_roundtrip_and_restricted_options(self):
        action = assistant.validate_action({"type": "start_cut", "url": "https://example.com/video", "options": {"count": 5}})
        with mock.patch.object(jobs := assistant.jobs, "submit_project") as submit:
            result = assistant.apply(assistant.ApplyIn(actions=[action]))
        self.assertTrue(result["results"][0]["ok"])
        submit.assert_called_once()

    def test_agent_has_six_step_limit_and_combined_undo(self):
        pid = self.project["id"]
        def answer(body):
            return {"reply": "edit", "engine": "test-model", "actions": [
                {"type": "update_project", "project_id": pid, "values": {"sub_size": 120}}]}
        with mock.patch.object(assistant, "chat", side_effect=answer) as chat:
            result = assistant.agent(assistant.ChatIn(message="test", project_id=pid))
        self.assertEqual(chat.call_count, 6)
        self.assertEqual(len(result["steps"]), 6)
        assistant.undo(assistant.UndoIn(token=result["undo_token"]))
        self.assertEqual(db.get_project(pid)["options"]["sub_size"], self.project["options"]["sub_size"])

    def test_agent_undo_restores_fields_changed_in_different_steps(self):
        original = settings.get()
        answers = [{"reply": "edit", "engine": "test-model", "actions": [
            {"type": "set_settings", "values": values}]} for values in (
                {"cpu_cap": 40}, {"render_power": 50}, {"cpu_cap": 60})]
        answers.append({"reply": "done", "engine": "test-model", "actions": []})
        with mock.patch.object(assistant, "chat", side_effect=answers), \
             mock.patch.object(assistant, "_apply_settings", side_effect=settings.update):
            result = assistant.agent(assistant.ChatIn(message="test"))
            self.assertEqual(settings.get()["cpu_cap"], 60)
            self.assertEqual(settings.get()["render_power"], 50)
            assistant.undo(assistant.UndoIn(token=result["undo_token"]))
        self.assertEqual(settings.get()["cpu_cap"], original["cpu_cap"])
        self.assertEqual(settings.get()["render_power"], original["render_power"])

    def test_old_clip_undo_restores_default_speed(self):
        clip = db.add_clip(self.project["id"], 0, 0, 20, 1, "Title", "Hook", "Caption", [], {}, "ready")
        def finish(cid, payload):
            db.update_clip(cid, settings=db.get_clip(cid)["settings"] | payload)
            return True
        with mock.patch.object(assistant.jobs, "submit_rerender", side_effect=finish) as submit:
            result = assistant.apply(assistant.ApplyIn(actions=[
                {"type":"rerender_clip", "clip_id":clip["id"], "values":{"speed":1.25}}]))
            assistant.undo(assistant.UndoIn(token=result["undo_token"]))
        self.assertEqual(submit.call_args.args[1], {"speed":1.0})
        self.assertEqual(db.get_clip(clip["id"])["settings"]["speed"], 1.0)

    def test_clip_undo_preserves_newer_manual_edit(self):
        clip = db.add_clip(self.project["id"], 0, 0, 20, 1, "Title", "Hook", "Caption", [], {}, "ready")
        with mock.patch.object(assistant.jobs, "submit_rerender", return_value=True):
            result = assistant.apply(assistant.ApplyIn(actions=[
                {"type":"rerender_clip", "clip_id":clip["id"], "values":{"speed":1.25}}]))
        db.update_clip(clip["id"], settings={"speed":1.5})
        from fastapi import HTTPException
        with self.assertRaises(HTTPException):
            assistant.undo(assistant.UndoIn(token=result["undo_token"]))
        self.assertEqual(db.get_clip(clip["id"])["settings"]["speed"], 1.5)
