# ============================================================
# TESTS: hybrid retrieval, decision policy, LLM abstraction / RAG grounding
# ============================================================
import pytest
from tests.helpers import supervisor_user

from backend.llm.llm_service import LLMService, build_context
from backend.retrieval import manager
from backend.retrieval.decision import DecisionParams, decide
from backend.retrieval.index import KnowledgeIndex
from backend.retrieval.router import RouterPrediction


@pytest.fixture
def idx(ctx):
    return manager.get_index(ctx.db())


def test_retrieval_returns_required_fields(idx):
    res = idx.search("how do I reset my password", 5)
    assert res
    d = res[0].to_dict()
    for k in ("policy_id", "policy_code", "title", "score", "retrieval_method", "supporting_content", "metadata", "category"):
        assert k in d
    assert res == sorted(res, key=lambda r: -r.score)


@pytest.mark.parametrize("method", ["lexical", "semantic", "hybrid"])
def test_all_three_retrieval_methods_work_and_label_themselves(idx, method):
    res = idx.search("wifi keeps disconnecting on my laptop", 3, method)
    assert res and all(r.method == method for r in res)


def test_semantic_signal_is_typo_tolerant(idx):
    clean = {r.category for r in idx.search("install excel", 5, "semantic")}
    typo = {r.category for r in idx.search("installl excel", 5, "semantic")}
    assert clean & typo


def test_category_prior_boosts_matching_category(idx):
    cat = idx.categories[0]
    plain = idx.search("help with my request", 5, "hybrid")
    boosted = idx.search("help with my request", 5, "hybrid", category_probs={cat: 1.0}, weights={"meta": 1.0})
    assert boosted[0].category == cat and boosted[0].category_prior == 1.0
    assert plain  # sanity


def test_empty_index_and_empty_query_are_safe():
    assert KnowledgeIndex([]).search("anything") == []


def test_index_contains_only_published_policies_and_refreshes_on_publish(ctx):
    from sqlalchemy import select
    from backend.knowledge import policy_service as ps
    from database.models import User
    db = ctx.db()
    admin = supervisor_user(db)
    before = manager.get_index(db)
    p = ps.create_policy(db, title="Holographic badge printer calibration", keywords="holographic badge printer calibration",
                         content="Use the badge printer calibration wizard.", short_answer="Run the calibration wizard.",
                         status="DRAFT", actor=admin, category=db.scalar(select(ps.PolicyCategory)))
    db.commit()
    assert "Holographic badge printer calibration" not in [d["title"] for d in manager.get_index(db).docs]
    ps.approve_and_publish(db, p.versions[0], admin)
    db.commit()
    after = manager.get_index(db)                        # fingerprint changed -> rebuilt automatically
    assert after is not before
    assert after.search("holographic badge printer calibration", 1)[0].policy_code == p.policy_code


# ---------------------------------------------------------------- decision policy
P = DecisionParams(answer_threshold=0.35, unsupported_conf=0.5, clarify_conf=0.5)


def pred(**scope):
    return RouterPrediction(scope_probs=scope or {"in_scope": 1.0})


@pytest.mark.parametrize("text,score,expected", [
    ("hello", 0.0, "smalltalk"),
    ("tell me a joke about managers", 0.5, "unsupported"),
    ("I need help", 0.1, "clarify"),
    ("Any update on my laptop request?", 0.9, "ticket"),
    ("please raise a ticket for my monitor", 0.9, "ticket"),
    ("How do I reset my password?", 0.6, "answer"),
    ("The quantum projector flickers", 0.2, "ticket"),
])
def test_decision_rules(text, score, expected):
    assert decide(text, score, pred(), P).route == expected


def test_security_report_answers_and_also_ticket():
    d = decide("I got a suspicious email asking for my password", 0.6, pred(), P)
    assert d.route == "answer" and d.also_ticket


def test_router_scope_probabilities_drive_unsupported_and_clarify():
    assert decide("blah blah", 0.9, pred(unsupported=0.9, in_scope=0.1), P).route == "unsupported"
    assert decide("blah blah", 0.9, pred(clarify=0.9, in_scope=0.1), P).route == "clarify"


# ---------------------------------------------------------------- LLM abstraction / grounding
DOCS = [{"policy_code": "POL0001", "title": "Reset password", "category": "Password", "short_answer": "Use self-service.",
         "steps": ["Open portal", "Click forgot password"], "summary": "", "content": "", "prerequisites": "", "escalation_conditions": ""},
        {"policy_code": "POL0002", "title": "Unlock account", "category": "Password", "short_answer": "Wait 15 min.", "steps": []}]


def svc(provider="none", transport=None, key="k", model="m"):
    return LLMService({"LLM_PROVIDER": provider, "LLM_API_KEY": key, "LLM_MODEL": model}, transport)


def test_no_provider_gives_extractive_grounded_answer():
    r = svc("none").generate_grounded("reset password", DOCS)
    assert r.status == "fallback_extractive" and "[POL0001]" in r.text and "Open portal" in r.text and r.grounded


def test_openai_provider_cited_answer_is_accepted():
    seen = {}
    def transport(url, headers, payload):
        seen.update(url=url, headers=headers, payload=payload)
        return {"choices": [{"message": {"content": "Use the portal. [POL0001]"}}]}
    r = svc("openai", transport).generate_grounded("reset?", DOCS)
    assert r.status == "ok" and r.cited == ["POL0001"]
    assert seen["url"].endswith("/chat/completions") and seen["headers"]["Authorization"] == "Bearer k"
    assert "Never invent" in seen["payload"]["messages"][0]["content"]          # grounding instructions present
    assert "POLICY_ID: POL0001" in seen["payload"]["messages"][1]["content"]    # retrieved context supplied


def test_anthropic_provider_shape():
    seen = {}
    def transport(url, headers, payload):
        seen.update(url=url, headers=headers, payload=payload)
        return {"content": [{"type": "text", "text": "Do X. [POL0002]"}]}
    r = svc("anthropic", transport).generate_grounded("unlock?", DOCS)
    assert r.status == "ok" and seen["url"].endswith("/v1/messages") and seen["headers"]["x-api-key"] == "k" and "system" in seen["payload"]


def test_uncited_or_invented_citation_is_rejected_for_extractive_fallback():
    for bad in ("Just do something.", "Do it. [POL9999]"):
        r = svc("openai", lambda u, h, p, b=bad: {"choices": [{"message": {"content": b}}]}).generate_grounded("q", DOCS)
        assert r.status == "fallback_extractive" and "POL9999" not in r.text and "[POL0001]" in r.text


def test_no_answer_sentinel_is_surfaced():
    r = svc("openai", lambda u, h, p: {"choices": [{"message": {"content": "NO_ANSWER"}}]}).generate_grounded("q", DOCS)
    assert r.status == "no_answer" and r.text == ""


def test_provider_errors_fall_back_without_raising():
    def boom(u, h, p):
        raise TimeoutError("network down")
    r = svc("openai", boom).generate_grounded("q", DOCS)
    assert r.status == "error" and "[POL0001]" in r.text and "network down" in r.error


def test_missing_key_means_disabled_and_no_network_attempt():
    s = LLMService({"LLM_PROVIDER": "openai", "LLM_API_KEY": "", "LLM_MODEL": ""})
    assert not s.enabled and s.generate_grounded("q", DOCS).status == "fallback_extractive"


def test_context_builder_includes_ids_and_steps():
    ctx = build_context(DOCS)
    assert "POLICY_ID: POL0001" in ctx and "1. Open portal" in ctx


def test_no_documents_means_no_answer():
    assert svc().generate_grounded("q", []).status == "no_answer"


def test_api_key_is_not_in_source_tree():
    import pathlib, re
    root = pathlib.Path(__file__).resolve().parents[1]
    hits = [str(p) for p in root.rglob("*.py") if "tests" not in p.parts and re.search(r"sk-[A-Za-z0-9]{20,}", p.read_text(errors="ignore"))]
    assert hits == []
