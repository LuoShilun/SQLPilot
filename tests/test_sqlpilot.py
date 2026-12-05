import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

import httpx

from sqlpilot.benchmark import scores_for_ratio
from sqlpilot.catalog import Catalog, Column, Relationship, Table
from sqlpilot.database import Result, SQLiteDatabase
from sqlpilot.model import Candidate, Intent, Model
from sqlpilot.pipeline import Pilot
from sqlpilot.review import REVIEW_SYSTEM
from sqlpilot.retrieval import Retriever
from sqlpilot.safety import QueryError, check_sql
from sqlpilot.settings import Settings


class PredictableModel:
    def __init__(self, answers):
        self.answers = iter(answers)
        self.contexts = []

    def extract_intent(self, question, evidence):
        return Intent("query", "Count available products", metrics=("product count",), model="intent-test")

    def generate(self, system, question, context):
        if system == REVIEW_SYSTEM:
            return Candidate("", "", "sql-test")
        self.contexts.append(context)
        return Candidate(next(self.answers), "Count rows", "sql-test")


class SqlPilotTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "fixture.sqlite"
        with closing(sqlite3.connect(path)) as connection:
            connection.executescript("""
                CREATE TABLE product (id INTEGER PRIMARY KEY, category TEXT, premium INTEGER);
                INSERT INTO product VALUES (1, 'life', 200), (2, 'life', 300), (3, 'auto', 150);
            """)
        self.database = SQLiteDatabase(path)

    def test_read_only_and_multiple_statement_boundary(self):
        self.assertEqual(self.database.execute("SELECT COUNT(*) FROM product").rows, [(3,)])
        with self.assertRaises(QueryError):
            self.database.execute("SELECT 1; SELECT 2")
        with self.assertRaises(QueryError):
            self.database.execute("UPDATE product SET premium = 0")
        self.assertEqual(self.database.execute("SELECT SUM(premium) FROM product").rows, [(650,)])

    def test_cte_and_conditional_aggregation(self):
        sql = """WITH totals AS (
            SELECT COUNT(*) AS n FROM product WHERE category = 'life' AND premium >= 200
        )
        SELECT (SELECT n FROM totals) AS x FROM totals"""
        self.assertEqual(self.database.execute(sql).rows, [(2,)])

    def test_insurance_column_boundary(self):
        catalog = Catalog("postgres", (Table("policyinfo", (Column("policystatus", "text"),)),),
                          hidden_columns=frozenset({"name", "phonenumber"}))
        check_sql("SELECT policystatus, COUNT(*) FROM policyinfo GROUP BY policystatus", catalog)
        for sql in ("SELECT phonenumber FROM policyinfo", "SELECT * FROM policyinfo",
                    "SELECT p FROM policyinfo AS p"):
            with self.subTest(sql=sql), self.assertRaises(QueryError):
                check_sql(sql, catalog)

    def test_insurance_rewrites_wildcard_and_validates_the_new_query(self):
        catalog = Catalog("postgres", (Table("policyinfo", (Column("policystatus", "text"),)),),
                          hidden_columns=frozenset({"name", "phonenumber"}))
        with self.assertRaises(QueryError) as error:
            check_sql("SELECT phonenumber FROM policyinfo", catalog)
        self.assertFalse(error.exception.repairable)
        original = "WITH filtered AS (SELECT * FROM policyinfo) SELECT COUNT(*) FROM filtered"
        repaired = "WITH filtered AS (SELECT policystatus FROM policyinfo) SELECT COUNT(*) FROM filtered"
        model = PredictableModel([original, repaired])
        database = Mock(catalog=catalog)
        executed = []

        def execute(statement, **_):
            check_sql(statement, catalog)
            executed.append(statement)
            return Result(("count",), [(3,)], 0)

        database.execute.side_effect = execute
        outcome = Pilot(database, model).run("查询保单数量")

        self.assertEqual([a.status for a in outcome.attempts], ["blocked", "ok"])
        self.assertEqual(outcome.result.rows, [(3,)])
        self.assertEqual(executed, [repaired])
        self.assertIn("逐一列出所需的开放字段", model.contexts[1])
        self.assertIn("SQL 自纠：已生成修订版", [event["title"] for event in outcome.events])

    def test_intent_and_repair_emit_ordered_events(self):
        model = PredictableModel(["SELECT missing FROM product", "SELECT COUNT(*) FROM product"])
        events = []
        outcome = Pilot(self.database, model).run("产品一共有几条记录？", on_event=events.append)
        self.assertEqual(outcome.status, "ok")
        self.assertEqual(outcome.result.rows, [(3,)])
        self.assertEqual([a.status for a in outcome.attempts], ["execution", "ok"])
        self.assertEqual([(e["stage"], e["state"]) for e in events if e["state"] != "running"],
                         [("intent", "done"), ("schema", "done"), ("plan", "done"),
                          ("generation", "done"), ("execution", "failed"),
                          ("repair", "done"), ("review", "done"), ("execution", "done")])
        self.assertIn("意图摘要（仅供参考）", model.contexts[0])
        self.assertIn('"product"', model.contexts[0])
        self.assertIn("上一轮 SQL：SELECT missing FROM product", model.contexts[1])
        self.assertIn("校验或执行错误：", model.contexts[1])

    def test_empty_sql_rechecks_full_schema(self):
        with closing(sqlite3.connect(self.database.path)) as connection, connection:
            for name in ("agent", "branch", "customer", "employee", "zledger", "receipt", "shipment"):
                connection.execute(f"CREATE TABLE {name} (id INTEGER)")
            connection.execute("INSERT INTO zledger VALUES (1)")
        database = SQLiteDatabase(self.database.path)
        model = Mock()
        model.extract_intent.return_value = Intent("query", "产品数量")
        model.generate.side_effect = [
            Candidate("", "", "test", status="unavailable", reason="当前候选表无台账。"),
            Candidate("SELECT COUNT(*) FROM zledger", "", "test"),
        ]
        result = Pilot(database, model).run("统计 product 的台账记录数", repairs=1)
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.result.rows, [(1,)])
        first, second = model.generate.call_args_list
        self.assertNotIn('"zledger"', first.args[2])
        self.assertIn("完整可用表结构", second.args[2])
        self.assertIn('"zledger"', second.args[2])
        self.assertIn("复核完整可用 Schema", [event["title"] for event in result.events])

    def test_semantic_review_uses_real_filter_values_and_executes_revision(self):
        model = Mock()
        model.extract_intent.return_value = Intent("query", "车险产品数量")
        initial = "SELECT COUNT(*) FROM product WHERE category = 'vehicle'"
        revision = "SELECT COUNT(*) FROM product WHERE category = 'auto'"
        model.generate.side_effect = [Candidate(initial, "", "test"),
                                      Candidate(revision, "核实车险类别为 auto", "test")]

        outcome = Pilot(self.database, model).run("车险产品数量")

        self.assertEqual(outcome.result.rows, [(1,)])
        first, review = outcome.attempts
        self.assertEqual((first.status, first.sql, review.status, review.sql),
                         ("semantic_review", initial, "ok", revision))
        review_context = model.generate.call_args.args[2]
        self.assertIn('"product.category": {"values": ["life", "auto"]}', review_context)

    def test_invalid_semantic_revision_preserves_executable_result(self):
        model = Mock()
        model.extract_intent.return_value = Intent("query", "保费总额")
        model.generate.side_effect = [Candidate("SELECT SUM(premium) FROM product", "", "test"),
                                      Candidate("DELETE FROM product", "", "test")]

        outcome = Pilot(self.database, model).run("保费总额")

        self.assertEqual(outcome.status, "ok")
        self.assertEqual(outcome.result.rows, [(650,)])
        self.assertIn(("review", "fallback"), [(e["stage"], e["state"]) for e in outcome.events])

    def test_english_prompt_reaches_intent_generation_and_review(self):
        requests = []
        replies = iter((
            '{"kind":"query","rewritten_question":"How many products?"}',
            '{"plan":"Count products","sql":"SELECT COUNT(*) FROM product","status":"complete"}',
            '{"plan":"No revision needed","sql":"","reason":""}',
        ))

        def reply(request):
            requests.append(json.loads(request.content)["messages"])
            return httpx.Response(200, json={
                "choices": [{"finish_reason": "stop", "message": {"content": next(replies)}}],
            })

        config = Settings("sql-test", "https://model.example/v1", "fixture-key", 10,
                          Path("postgres.json"), Path("bird"), intent_model="intent-test")
        model = Model(config)
        model.close()
        question, evidence = "How many products?", "Count each row."
        with httpx.Client(transport=httpx.MockTransport(reply)) as client:
            model.client = client
            outcome = Pilot(self.database, model, english_prompt=True).run(question, evidence=evidence)

        self.assertEqual(outcome.result.rows, [(3,)])
        self.assertEqual(len(requests), 3)
        for messages, instruction in zip(requests, ("You extract intent", "Generate one safe", "Review an executed")):
            self.assertTrue(messages[0]["content"].startswith(instruction))
            self.assertEqual(json.loads(messages[1]["content"])["question"], question)
        self.assertEqual(json.loads(requests[0][1]["content"])["context"], evidence)
        self.assertIn("Supplementary evidence: " + evidence, requests[1][1]["content"])
        self.assertIn("Sampled column profiles", requests[2][1]["content"])

    def test_sqlite_timeout_supplies_execution_plan_to_one_repair(self):
        model = Mock()
        model.extract_intent.return_value = Intent("query", "产品数量")
        original = "SELECT COUNT(*) FROM product WHERE premium > 0"
        repaired = "SELECT COUNT(id) FROM product WHERE premium > 0"
        model.generate.side_effect = [Candidate(original, "", "test"), Candidate(repaired, "", "test")]
        results = [QueryError("timeout", "查询超时"), self.database.execute(repaired)]
        with patch.object(self.database, "execute", side_effect=results):
            outcome = Pilot(self.database, model).run("产品数量", repairs=1)

        self.assertEqual(outcome.result.rows, [(3,)])
        self.assertEqual([a.status for a in outcome.attempts], ["timeout", "ok"])
        self.assertIn("SQLite 执行计划", model.generate.call_args.args[2])
        self.assertIn("SCAN product", model.generate.call_args.args[2])

    def test_unverified_join_is_repaired_to_labeled_partial_result(self):
        catalog = Catalog(
            "postgres",
            (Table("policyinfo", (Column("customerid", "text"),)),
             Table("customerinfo", (Column("customerid", "bigint"),))),
            (Relationship("policyinfo", "customerid", "customerinfo", "customerid", False),),
            hidden_columns=frozenset({"name"}),
        )
        linked_sql = ("WITH policies AS (SELECT customerid AS code FROM policyinfo) "
                      "SELECT count(*) FROM customerinfo c LEFT JOIN policies p ON p.code = c.customerid::text")
        partial_sql = "SELECT customerid AS policy_customer_code, COUNT(*) FROM policyinfo GROUP BY customerid"
        database = Mock(catalog=catalog)

        def execute(statement, **_):
            check_sql(statement, catalog)
            return Result(("policy_customer_code", "count"), [("code-1", 2)], 0)

        database.execute.side_effect = execute
        model = Mock()
        model.extract_intent.return_value = Intent("query", "按客户统计保单数和保费")
        reason = "按保单侧客户编号统计。缺少客户映射和保费金额。"
        model.generate.side_effect = [Candidate(linked_sql, "", "test"),
                                      Candidate(partial_sql, "", "test", status="partial", reason=reason)]
        result = Pilot(database, model).run("按客户统计保单数和保费")
        self.assertEqual([item.status for item in result.attempts], ["unverified_join", "partial"])
        self.assertEqual(result.status, "partial")
        self.assertEqual(result.message, reason)
        self.assertEqual(result.result.rows, [("code-1", 2)])
        self.assertIn("缺少经过验证的编号映射", model.generate.call_args.args[2])

    def test_generation_clarifies_without_executing(self):
        model = Mock()
        model.extract_intent.return_value = Intent("query", "统计保费")
        model.generate.return_value = Candidate("", "", "test", status="clarify", reason="你要应缴还是实缴？")
        database = Mock(catalog=self.database.catalog)
        result = Pilot(database, model).run("统计保费")
        self.assertEqual(result.status, "clarify")
        self.assertEqual(result.message, "你要应缴还是实缴？")
        database.execute.assert_not_called()

    def test_retriever_expands_bridge(self):
        names = ("account", "shipment", "bridge", "employee", "weather", "sector", "office", "postal", "null")
        catalog = Catalog("sqlite", tuple(Table(name, (Column("id", "INTEGER"),)) for name in names),
                          (Relationship("account", "id", "bridge", "id"),
                           Relationship("bridge", "id", "shipment", "id")))
        group = Retriever(catalog).retrieve("account shipment", "")
        self.assertIn("bridge", group.bridges)
        self.assertIn("bridge", group.tables)

    def test_efficiency_metrics_use_correct_reward_buckets(self):
        self.assertEqual(scores_for_ratio(0), (0, 0))
        self.assertEqual(scores_for_ratio(1), (1, 1))
        self.assertAlmostEqual(scores_for_ratio(2)[1], 1.25 ** .5)
        self.assertAlmostEqual(scores_for_ratio(.25)[1], .5 ** .5)

    def test_deepseek_recovers_truncated_sql_and_counts_both_requests(self):
        requests = []
        hidden_text = "SELECT SUM(premium) FROM product"
        replies = iter((
            ("length", None, 650),
            ("length", "", 4096),
            ("stop", '{"sql":"SELECT COUNT(*) FROM product","status":"complete"}', 20),
        ))

        def reply(request):
            requests.append(json.loads(request.content))
            finish, content, tokens = next(replies)
            return httpx.Response(200, json={
                "choices": [{"finish_reason": finish, "message": {
                    "content": content, "reasoning_content": hidden_text,
                }}],
                "usage": {"prompt_tokens": 100, "completion_tokens": tokens},
            })

        config = Settings("deepseek-flash", "https://model.example/v1", "fixture-key", 10,
                          Path("postgres.json"), Path("bird"), intent_model="deepseek-v4-pro")
        model = Model(config)
        model.close()
        with httpx.Client(transport=httpx.MockTransport(reply)) as client:
            model.client = client
            outcome = Pilot(self.database, model).run("产品一共有几条记录？", repairs=1)

        self.assertEqual(outcome.status, "ok")
        self.assertEqual(outcome.result.rows, [(3,)])
        self.assertEqual((outcome.input_tokens, outcome.output_tokens), (300, 4766))
        self.assertEqual([a.status for a in outcome.attempts], ["model_error", "ok"])
        self.assertEqual(outcome.attempts[0].sql, "")
        self.assertIn("截断", outcome.attempts[0].message)
        self.assertIn(("intent", "fallback"), [(e["stage"], e["state"]) for e in outcome.events])
        self.assertNotIn(hidden_text, repr(outcome.public()))
        self.assertEqual(len(requests), 3)
        self.assertTrue(all(body["response_format"] == {"type": "json_object"} for body in requests))
        self.assertEqual([body["thinking"]["type"] for body in requests], ["disabled", "enabled", "disabled"])
        self.assertEqual(requests[1]["reasoning_effort"], "low")
        self.assertEqual(requests[1]["max_tokens"], 4096)
        self.assertEqual(requests[1]["messages"][1], requests[2]["messages"][1])

    def test_invalid_sql_format_retries_only_once_and_never_executes(self):
        requests = []

        def reply(request):
            body = json.loads(request.content)
            requests.append(body["model"])
            content = '{"kind":"query"}' if body["model"] == "intent-test" else '{"sql":["SELECT 1"]}'
            return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": content}}]})

        config = Settings("sql-test", "https://model.example/v1", "fixture-key", 10,
                          Path("postgres.json"), Path("bird"), intent_model="intent-test")
        model = Model(config)
        model.close()
        database = Mock(catalog=self.database.catalog)
        with httpx.Client(transport=httpx.MockTransport(reply)) as client:
            model.client = client
            outcome = Pilot(database, model).run("产品一共有几条记录？", repairs=4)

        self.assertEqual(outcome.status, "model_error")
        self.assertIn("字符串类型", outcome.message)
        self.assertEqual(requests, ["intent-test", "sql-test", "sql-test"])
        database.execute.assert_not_called()

    def test_dashscope_glm_54_probe_keeps_thinking_and_has_room_to_reply(self):
        def reply(request):
            self.assertEqual(request.url.path, "/compatible-mode/v1/chat/completions")
            body = json.loads(request.content)
            self.assertEqual(body["model"], "glm-5.4")
            self.assertNotIn("enable_thinking", body)
            self.assertEqual(body["reasoning_effort"], "low")
            self.assertEqual(body["max_tokens"], 1024)
            return httpx.Response(200, json={
                "model": body["model"],
                "choices": [{"finish_reason": "stop", "message": {"content": "OK"}}],
            })

        config = Settings("glm-5.4", "https://workspace.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
                          "fixture-key", 10, Path("postgres.json"), Path("bird"),
                          disable_thinking=True, intent_model="glm-5.4")
        model = Model(config)
        model.close()
        with httpx.Client(transport=httpx.MockTransport(reply)) as client:
            model.client = client
            self.assertEqual(model.probe(), ["glm-5.4"])

    def test_dashscope_deepseek_41_snapshot_uses_task_specific_output_settings(self):
        name = "deepseek-v4.1-flash-1017"
        config = Settings(name, "https://workspace.cn-beijing.maas.aliyuncs.com/compatible-mode/v1", "fixture-key",
                          10, Path("postgres.json"), Path("bird"), disable_thinking=False, intent_model=name)
        requests = []
        responses = iter(("OK", '{"kind":"query"}', '{"sql":"SELECT 1"}', '{"sql":"SELECT 1"}'))

        def reply(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200, json={
                "choices": [{"finish_reason": "stop", "message": {"content": next(responses)}}],
            })

        model = Model(config)
        model.close()
        with httpx.Client(transport=httpx.MockTransport(reply)) as client:
            model.client = client
            self.assertEqual(model.probe(), [name])
            self.assertEqual(model.extract_intent("Count products", "").kind, "query")
            self.assertEqual(model.generate("Return SQL as JSON", "Count products", "").sql, "SELECT 1")
            self.assertEqual(model.generate("Return SQL as JSON", "Count products", "", format_retry=True).sql, "SELECT 1")

        probe, intent, sql, retry = requests
        self.assertEqual([body["enable_thinking"] for body in requests], [False, False, True, False])
        self.assertEqual([body["max_tokens"] for body in requests], [512, 650, 4096, 3600])
        self.assertNotIn("response_format", probe)
        self.assertTrue(all(body["response_format"] == {"type": "json_object"} for body in (intent, sql, retry)))
        self.assertEqual(sql["reasoning_effort"], "low")
        self.assertNotIn("reasoning_effort", retry)

    def test_model_reads_responses_text_and_normalizes_usage(self):
        def reply(request):
            self.assertEqual(request.url.path, "/v1/responses")
            self.assertEqual(request.headers["Authorization"], "Bearer fixture-key")
            body = json.loads(request.content)
            self.assertFalse(body["store"])
            self.assertEqual(body["instructions"], "Generate SQL")
            self.assertEqual(json.loads(body["input"])["context"], "Product schema")
            self.assertNotIn("enable_thinking", body)
            return httpx.Response(200, json={
                "status": "completed", "model": "fixture-model",
                "output": [{"type": "reasoning", "summary": []}, {"type": "message", "content": [
                    {"type": "output_text", "text": '{"sql":"SELECT 1"}'},
                ]}],
                "usage": {"input_tokens": 12, "output_tokens": 8},
            })

        config = Settings("fixture-model", "https://model.example/v1", "fixture-key", 10,
                          Path("postgres.json"), Path("bird"), wire_api="responses")
        model = Model(config)
        model.client.close()
        with httpx.Client(transport=httpx.MockTransport(reply)) as client:
            model.client = client
            result = model.generate("Generate SQL", "A query", "Product schema")
        self.assertEqual(result, Candidate("SELECT 1", "", "fixture-model", 12, 8))


if __name__ == "__main__":
    unittest.main()
