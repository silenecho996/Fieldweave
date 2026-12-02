"""Offline retrieval, conversation, and citation checks against the shipped corpus."""

import argparse
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit


TOOLS_DIR = Path(__file__).resolve().parent
PROJECT_DIR = TOOLS_DIR.parent
FIXTURE = TOOLS_DIR / "research_cases.json"
IMAGING_QUESTION = "腹部 CT 肝脏分割可以考虑哪些方法？"


def ask(app, entries, case, question, **kwargs):
    return app.answer_question({"case": case, "mode": "auto", "question": question}, entries, **kwargs)


def retrieved_ids(result):
    ids = []
    for item in result.get("results", []):
        ids.extend([item["entry_id"]] if item.get("entry_id") else item.get("entry_ids", []))
    return list(dict.fromkeys(ids))


def result_route(result):
    return result.get("context", {}).get("route") or {
        "general": "general", "external": "literature",
    }.get(result.get("kind"), "knowledge")


def evaluate_retrieval(app, entries, fixture):
    records = []
    for case in fixture:
        result = ask(app, entries, case["case"], case["question"])
        candidates = ([item.get("target") for item in result.get("results", [])]
                      if case.get("mode") == "concept" else retrieved_ids(result))
        expected = set(case["targets"])
        route_ok = result_route(result) == "knowledge" and result.get("retrieval_case") == case["expect"]
        mode_ok = result.get("mode") == case.get("mode", "method")
        records.append({
            "id": case["id"], "routed_to_expected_case": route_ok,
            "top1": route_ok and mode_ok and any(candidate in expected for candidate in candidates[:1]),
            "hit_at_3": route_ok and mode_ok and any(candidate in expected for candidate in candidates[:3]),
            "got_case": result.get("retrieval_case") or result_route(result),
            "got_mode": result.get("mode"), "top3": candidates[:3], "expected": case["targets"],
        })
    return records


def evaluate_ordinary(app, entries, fixture):
    records = []
    profile = SimpleNamespace(provider="deepseek")
    for case in fixture:
        # The canned generation checks that ordinary turns get a model answer and no citations.
        with patch.object(app, "generate", return_value=("普通对话结果", "")):
            result = ask(app, entries, case["case"], case["question"], profile=profile)
        records.append({
            "id": case["id"], "got_route": result_route(result),
            "passed": result_route(result) == "general" and result.get("answer") == "普通对话结果"
            and not any(result.get(field) for field in ("results", "references", "external_sources")),
        })
    return records


def imaging_history(entries_by_id):
    # Fix the visible order independently of changes to the current ranker.
    items = [{"entry_id": item, "method": entries_by_id[item]["method"]}
             for item in ("MED-01", "MED-07", "MED-08")]
    return [
        {"question": IMAGING_QUESTION,
         "response": {"retrieval_case": "MED", "mode": "method", "source": "local", "results": items}},
        {"question": "收到，谢谢你", "response": {"kind": "general", "answer": "不客气"}},
    ]


def evaluate_follow_up(app, entries, fixture):
    histories = {"imaging": imaging_history({entry["entry_id"]: entry for entry in entries})}
    records = []
    for case in fixture:
        history = histories[case["history"]]
        result = ask(app, entries, case["case"], case["question"], recent=history)
        context = result.get("context", {})
        context_matches = context.get("anchor_turns_back", 0) == case["turns_back"]
        case_matches = case["route"] != "knowledge" or (
            result.get("retrieval_case") == history[0]["response"]["retrieval_case"] and bool(retrieved_ids(result))
        )
        focus_matches = "focus" not in case or (
            context.get("focus_ids") == case["focus"] and retrieved_ids(result) == case["focus"]
        )
        records.append({
            "id": case["id"],
            "passed": result_route(result) == case["route"] and context_matches and case_matches and focus_matches,
            "got_route": result_route(result), "got_turns_back": context.get("anchor_turns_back", 0),
            "got_focus": context.get("focus_ids", []), "expected_focus": case.get("focus"),
        })
    return records


def web_link_format(link):
    try:
        parsed = urlsplit(link)
        return parsed.scheme in {"http", "https"} and bool(parsed.hostname) and parsed.username is None
    except ValueError:
        return False


def evaluate_citations(app, entries, fixture):
    seed = ask(app, entries, "MED", IMAGING_QUESTION)
    seed_ids = retrieved_ids(seed)
    if not seed_ids:
        raise RuntimeError("The citation controls require at least one retrieved entry")
    records = []
    profile = SimpleNamespace(provider="deepseek")
    for case in fixture:
        answer = case["answer"].format(hit=seed_ids[0])
        with patch.object(app, "generate", return_value=(answer, "")):
            result = ask(app, entries, "MED", IMAGING_QUESTION, profile=profile)
        visible = bool(result.get("answer"))
        references = result.get("references", [])
        reference_ids = [reference["entry_id"] for reference in references]
        links = [link for reference in references for link in reference.get("links", [])]
        correct_references = bool(references) and set(reference_ids) == set(seed_ids) and all(
            web_link_format(link) for link in links
        )
        records.append({
            "id": case["id"], "passed": visible == case["accepted"] and correct_references,
            "accepted": visible, "expected_accepted": case["accepted"], "references_preserved": correct_references,
        })
    return records


def evaluate(project):
    if not (project / "src" / "app.py").is_file():
        raise SystemExit(f"Fieldweave source directory not found under {project}")
    sys.path.insert(0, str(project / "src"))
    import app
    import search

    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    entries = search.load_entries(search.DEFAULT_DB)
    retrieval = evaluate_retrieval(app, entries, fixture["retrieval"])
    ordinary = evaluate_ordinary(app, entries, fixture["ordinary"])
    follow_up = evaluate_follow_up(app, entries, fixture["follow_up"])
    citations = evaluate_citations(app, entries, fixture["citations"])
    summary = {}
    for metric in ("routed_to_expected_case", "top1", "hit_at_3"):
        summary["retrieval_" + metric] = [sum(item[metric] for item in retrieval), len(retrieval)]
    for name, cases in (("ordinary", ordinary), ("follow_up", follow_up), ("citations", citations)):
        summary[name] = [sum(item["passed"] for item in cases), len(cases)]
    return {
        "project": str(project), "corpus_records": len(entries),
        "corpus_sha256": hashlib.sha256(search.DEFAULT_DB.read_bytes()).hexdigest(),
        "fixture_sha256": hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
        "summary": summary, "retrieval": retrieval, "ordinary": ordinary, "follow_up": follow_up,
        "citations": citations,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=PROJECT_DIR,
                        help="Fieldweave directory to evaluate, defaults to the current project")
    parser.add_argument("--json", action="store_true", help="Print all case results as JSON")
    args = parser.parse_args()
    report = evaluate(args.project.resolve())
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    print(report["project"])
    print(f"Corpus: {report['corpus_records']} rows ({report['corpus_sha256'][:12]})")
    print(f"Fixture: {report['fixture_sha256'][:12]}")
    for metric, (passed, total) in report["summary"].items():
        print(f"{metric}: {passed}/{total}")
    for category, criterion in (("retrieval", "top1"), ("ordinary", "passed"),
                                ("follow_up", "passed"), ("citations", "passed")):
        for item in report[category]:
            if not item[criterion]:
                print(f"  {category}: {item['id']} {json.dumps(item, ensure_ascii=False)}")


if __name__ == "__main__":
    main()
