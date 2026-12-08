"""Topic catalog and curated links to existing knowledge entries."""

import re
from knowledge import CASE_PRESETS
from search import COMMON_TERMS, normalize_search_text, search


BUILT_IN_TOPICS = {
    **{code: {"label": case["label"], "discipline": case.get("discipline", "")}
       for code, case in CASE_PRESETS.items()},
    "CV": {"label": "计算机视觉"},
    "STAT": {"label": "统计学"},
    "DS": {"label": "数据科学"},
}

# Shared methods keep their original study context, ID and evidence.
SHARED_ENTRY_TOPICS = {
    **dict.fromkeys(("MED-01", "MED-02", "MED-03", "MED-04", "MED-05", "MED-06", "MED-07",
                     "MED-08", "MED-09", "MED-10", "MED-13", "MED-14", "MED-17", "MED-18"), "CV"),
    **dict.fromkeys(("EPI-03", "EPI-04", "EPI-05", "EPI-06", "EPI-08", "EPI-09", "EPI-10",
                     "EPI-13", "EPI-16", "FIN-09"), "STAT"),
    **dict.fromkeys(("FIN-01", "FIN-02", "FIN-03", "FIN-04", "FIN-05", "FIN-06", "FIN-07", "FIN-08",
                     "FIN-11", "FIN-14", "FIN-16", "EPI-20"), "DS"),
}


def topic_catalog(custom_topics=()):
    return {**BUILT_IN_TOPICS, **{topic["code"]: topic for topic in custom_topics}}


def entry_topics(entry):
    case = entry["case_code"]
    try:
        entry_id = entry["entry_id"]
    except (KeyError, IndexError):
        return (case,)
    shared = SHARED_ENTRY_TOPICS.get(entry_id)
    return (case, shared) if shared and shared != case else (case,)


def short_alignment_subject(text):
    text = normalize_search_text(text).strip("？?。!！ ")
    if not re.fullmatch(r"[\u3400-\u9fff]{2,12}", text):
        return ""
    subject = re.sub(r"(?:分析|评估|比较|对照|对齐)$", "", text)
    return subject if len(subject) >= 2 and subject not in COMMON_TERMS else ""


def alignment_matches(text, entries, limit=24):
    if limit <= 0:
        return []
    matches = search(text, entries, limit=limit)
    if matches or not (subject := short_alignment_subject(text)):
        return matches
    # A short topical phrase can contain just one meaningful Chinese token.
    # Require a literal match in a primary field before relaxing the search.
    fields = {"method": 4, "concept": 4, "scenario": 2}
    matched = [(sum(weight for field, weight in fields.items()
                    if subject in normalize_search_text(entry[field])), entry) for entry in entries]
    return [entry for score, entry in sorted(matched, key=lambda item: (-item[0], item[1]["entry_id"]))[:limit]
            if score]
