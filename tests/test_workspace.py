import json
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from sqlpilot.app import app
from sqlpilot.evaluation_jobs import EvaluationJobs
from sqlpilot.model import Candidate, Intent
from sqlpilot.settings import Settings
from sqlpilot.workspace import Workspace, chunks


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.bird = self.root / "bird"
        db_path = self.bird / "dev_databases" / "trial" / "trial.sqlite"
        db_path.parent.mkdir(parents=True)
        with closing(sqlite3.connect(db_path)) as connection, connection:
            connection.execute("CREATE TABLE product (id INTEGER)")
            connection.execute("INSERT INTO product VALUES (1)")
        config = self.root / "postgres.json"
        config.write_text(json.dumps({"host": "db.example", "port": 5432, "user": "reader",
                                      "dbname": "insurance", "password": "postgres-secret"}), encoding="utf-8")
        settings = Settings("generate", "https://model.example/v1", "test-secret", 10,
                            config, self.bird, False, "intent")
        self.workspace = Workspace(settings, self.root / "workspace.json")
        applied = patch("sqlpilot.app.WORKSPACE", self.workspace)
        applied.start()
        self.addCleanup(applied.stop)
        self.client = TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000))
        self.addCleanup(self.client.close)

    def test_settings_redact_credentials_and_refuse_foreign_browser_origin(self):
        reply = self.client.get("/api/settings")
        self.assertEqual(reply.status_code, 200)
        self.assertNotIn("test-secret", reply.text)
        self.assertNotIn("postgres-secret", reply.text)
        denied = self.client.put("/api/settings/rag", json={"top_k": 1},
                                 headers={"Origin": "https://unrelated.example"})
        self.assertEqual(denied.status_code, 403)

    def test_changing_provider_requires_its_key(self):
        values = {"base_url": "https://model.example/v1", "model": "updated", "intent_model": "intent",
                  "timeout": 12, "api_key": ""}
        self.assertEqual(self.client.put("/api/settings/model", json=values).status_code, 200)
        self.assertEqual(self.workspace.settings(self.workspace.read()).api_key, "test-secret")
        values["base_url"] = "https://another.example/v1"
        self.assertEqual(self.client.put("/api/settings/model", json=values).status_code, 422)
        self.assertEqual(self.workspace.settings(self.workspace.read()).base_url, "https://model.example/v1")
        values.update(api_key="new-fixture-key", wire_api="responses")
        reply = self.client.put("/api/settings/model", json=values)
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json()["model"]["wire_api"], "responses")
        self.assertNotIn("new-fixture-key", reply.text)

    def test_saved_model_profiles_keep_credentials_separate_and_can_be_selected(self):
        values = {"name": "候选服务", "base_url": "https://other.example/v1", "model": "other-sql",
                  "intent_model": "other-intent", "timeout": 18, "wire_api": "responses", "api_key": "other-secret"}
        # A legacy workspace can already contain its own credential and protocol.
        self.workspace._write({"model": {"api_key": "legacy-secret", "model": "legacy", "wire_api": "responses"}})
        response = self.client.post("/api/settings/models", json=values)
        self.assertEqual(response.status_code, 201)
        profile_id = response.json()["saved_model_profile"]
        self.assertEqual(response.json()["active_model_profile"], "default")
        self.assertNotIn("other-secret", response.text)
        self.assertNotIn("legacy-secret", response.text)
        self.assertEqual({item["model"] for item in response.json()["model_profiles"]}, {"legacy", "other-sql"})
        mock_path = "sqlpilot.app.Model"
        with patch(mock_path) as factory:
            factory.return_value.generate.return_value = Candidate("SELECT COUNT(*) FROM product", "", "other-sql")
            question = {"source": "bird", "db_id": "trial", "question": "统计商品数", "mode": "baseline"}
            query = self.client.post("/api/query", json=question | {"model_profile_id": profile_id})
            self.assertEqual(query.json()["result"]["rows"], [[1]])
            settings = factory.call_args.args[0]
            self.assertEqual((settings.model, settings.api_key, settings.wire_api), ("other-sql", "other-secret", "responses"))
            self.client.post("/api/query", json=question)
            self.assertEqual(factory.call_args.args[0].api_key, "legacy-secret")
        edited = self.client.put(f"/api/settings/models/{profile_id}", json=values | {"api_key": "", "name": "对照服务"})
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(self.workspace.settings(self.workspace.read(), profile_id).api_key, "other-secret")
        activated = self.client.post(f"/api/settings/models/{profile_id}/activate").json()
        self.assertEqual(activated["model"]["model"], "other-sql")
        denied = self.client.post(f"/api/settings/models/{profile_id}/activate", headers={"Origin": "https://outside.example"})
        self.assertEqual(denied.status_code, 403)

    def test_new_profile_can_reuse_the_same_endpoint_key_only_when_requested(self):
        payload = {"name": "快速新增", "model": "other-model", "base_url": "https://model.example/v1/",
                   "timeout": 40, "reuse_profile_id": "default"}
        created = self.client.post("/api/settings/models", json=payload)
        self.assertEqual(created.status_code, 201)
        profile_id = created.json()["saved_model_profile"]
        profile = self.workspace.settings(self.workspace.read(), profile_id)
        self.assertEqual((profile.model, profile.intent_model, profile.api_key), ("other-model", "other-model", "test-secret"))
        self.assertNotIn("test-secret", created.text)
        changed = payload | {"name": "其他接口", "base_url": "https://another.example/v1"}
        self.assertEqual(self.client.post("/api/settings/models", json=changed).status_code, 422)
        self.assertEqual(self.workspace.active_profile(self.workspace.read()), "default")

    def test_workbench_serves_versioned_scripts(self):
        response = self.client.get("/")
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertRegex(response.text, r'/static/settings\.js\?v=[a-f0-9]{12}')
        self.assertIn('id="query-prompt-language"', response.text)
        self.assertIn('name="prompt_language"', response.text)

    def test_rag_markdown_sections_keep_questions_with_their_sql(self):
        a = "## 统计保单\n" + "保单统计口径。" * 70 + "\n```sql\nSELECT COUNT(*) FROM policyinfo;\n```"
        b = "## 统计客户\n```sql\nSELECT COUNT(*) FROM customerinfo;\n```"
        self.assertEqual(chunks(a + "\r\n\r\n---\r\n\r\n" + b), [a, b])

    def test_demo_uses_a_separate_database_with_the_same_read_only_login(self):
        payload = self.workspace.postgres({}) | {"password": "", "bird_dir": str(self.bird),
                                                   "demo_dbname": "insurance_demo"}
        saved = self.client.put("/api/settings/database", json=payload)
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json()["demo_dbname"], "insurance_demo")
        self.assertNotIn("postgres-secret", saved.text)
        data = self.workspace.read()
        self.assertEqual(self.workspace.postgres(data)["dbname"], "insurance")
        self.assertEqual(self.workspace.postgres(data, demo=True),
                         self.workspace.postgres(data) | {"dbname": "insurance_demo"})
        self.assertEqual(self.client.put("/api/settings/database", json=payload | {"demo_dbname": "insurance"}).status_code, 422)

    def test_document_is_retrieved_only_when_enabled_and_in_scope(self):
        doc = {"name": "产品规则", "text": "琥珀编号指 product 表的 id。", "scope": "bird",
               "bird_db_id": "trial"}
        created = self.client.post("/api/settings/documents", json=doc)
        self.assertEqual(created.status_code, 201)
        self.assertNotIn(doc["text"], created.text)
        meta = created.json()["rag"]["documents"][0]
        self.assertEqual(meta["chunks"], 1)
        self.assertFalse(self.workspace.knowledge(self.workspace.read(), "insurance"))
        self.assertFalse(self.workspace.knowledge(self.workspace.read(), "bird", db_id="another_database"))

        with patch("sqlpilot.app.Model") as factory:
            model = factory.return_value
            model.extract_intent.return_value = Intent("query", "统计琥珀编号数量")
            model.generate.return_value = Candidate("SELECT COUNT(*) FROM product", "", "test")
            question = {"source": "bird", "db_id": "trial", "question": "统计琥珀编号数量"}
            answer = self.client.post("/api/query/stream", json=question | {"prompt_language": "en"})
            last = json.loads(answer.text.splitlines()[-1])["result"]
            self.assertEqual(last["result"]["rows"], [[1]])
            self.assertIn("产品规则", last["knowledge"][0]["key"])
            self.assertIn(doc["text"], model.generate.call_args.args[2])
            model.extract_intent.assert_called_once_with(question["question"], "", english_prompt=True)
            self.assertTrue(model.generate.call_args.args[0].startswith("Review an executed"))
            without = self.client.post("/api/query", json=question | {"use_rag": False}).json()
            self.assertFalse(without["knowledge"])
            self.assertNotIn(doc["text"], model.generate.call_args.args[2])
            self.assertTrue(model.generate.call_args.args[0].startswith("你负责复核"))
            self.assertEqual(model.extract_intent.call_count, 2)
            self.client.patch(f"/api/settings/documents/{meta['id']}", json={"enabled": False})
            self.assertFalse(self.client.post("/api/query", json=question).json()["knowledge"])

    def test_ui_evaluation_uses_only_selected_documents_and_run_models(self):
        question = {"question_id": 1, "db_id": "trial", "difficulty": "simple",
                    "question": "统计琥珀编号数量", "evidence": "", "SQL": "SELECT COUNT(id) FROM product"}
        (self.bird / "mini_dev_sqlite.jsonl").write_text(json.dumps(question) + "\n", encoding="utf-8")
        jobs = EvaluationJobs(self.root / "runs")
        text = "琥珀编号指 product 表的 id。"
        saved = self.client.post("/api/settings/models", json={
            "name": "BIRD 对照", "model": "saved-generator", "intent_model": "saved-intent",
            "base_url": "https://eval.example/v1", "api_key": "eval-secret", "timeout": 30,
        }).json()
        profile_id = saved["saved_model_profile"]
        for name, body, scope in [("产品规则", text, "bird"), ("额外规则", text + "额外条款。", "all"),
                                  ("保险规则", text, "insurance")]:
            response = self.client.post("/api/settings/documents", json={"name": name, "text": body, "scope": scope})
            self.assertEqual(response.status_code, 201)

        with patch("sqlpilot.app.EVALUATIONS", jobs), patch("sqlpilot.benchmark.Model") as factory:
            model = factory.return_value
            model.extract_intent.return_value = Intent("query", question["question"], model="intent-variant")
            model.generate.return_value = Candidate("SELECT COUNT(*) FROM product", "", "generate-variant")
            options = self.client.get("/api/evaluations/options").json()
            self.assertEqual(options["dataset"]["questions"], 1)
            doc_ids = {doc["name"]: doc["id"] for doc in options["documents"]}
            self.assertEqual(set(doc_ids), {"产品规则", "额外规则"})
            config = {"model": "generate-variant", "intent_model": "intent-variant", "limit": 1,
                      "prompt_language": "en",
                      "document_ids": [doc_ids["产品规则"]], "model_profile_id": profile_id}
            rejected = self.client.post("/api/evaluations/runs", json=config | {"mode": "baseline"})
            self.assertEqual(rejected.status_code, 422)
            started = self.client.post("/api/evaluations/runs", json=config)
            self.assertEqual(started.status_code, 202)
            self.assertEqual(started.json()["prompt_language"], "en")
            run_id = started.json()["id"]
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and jobs.get(run_id)["status"] in {"queued", "running"}:
                time.sleep(0.01)

            history = self.client.get("/api/evaluations/runs")
            run = history.json()[0]
            self.assertEqual(run["status"], "completed", run.get("message"))
            self.assertEqual(run["summary"]["ex_pct"], 100.0)
            self.assertEqual(run["prompt_language"], "en")
            self.assertEqual(run["summary"]["prompt_language"], "en")
            self.assertEqual(run["model"], "generate-variant")
            self.assertEqual(run["intent_model"], "intent-variant")
            self.assertEqual(run["model_profile"]["id"], profile_id)
            self.assertNotIn("test-secret", history.text)
            self.assertNotIn("eval-secret", history.text)
            self.assertNotIn(text, history.text)
            download = self.client.get(f"/api/evaluations/runs/{run_id}/predictions")
            self.assertEqual(download.status_code, 200)
            self.assertIn("产品规则", json.loads(download.text)["retrieved_sources"][0])
            context = model.generate.call_args_list[0].args[2]
            self.assertTrue(model.generate.call_args_list[0].args[0].startswith("Generate one safe"))
            model.extract_intent.assert_called_once_with(question["question"], "", english_prompt=True)
            self.assertIn(text, context)
            self.assertNotIn("额外条款", context)
            for call in model.generate.call_args_list:
                self.assertNotIn(question["SQL"], call.args[2])
            self.assertEqual(factory.call_args.args[0].model, "generate-variant")
            self.assertEqual(factory.call_args.args[0].base_url, "https://eval.example/v1")
            self.assertEqual(factory.call_args.args[0].api_key, "eval-secret")
            self.assertEqual(self.workspace.settings(self.workspace.read()).model, "generate")


if __name__ == "__main__":
    unittest.main()
