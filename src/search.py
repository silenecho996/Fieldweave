"""从跨学科科研知识库中检索最多三条相关记录。"""

import argparse
from collections import Counter
from contextlib import closing
from functools import lru_cache
from math import log
from pathlib import Path
import re
import sqlite3
import unicodedata


DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "knowledge-base.sqlite3"
TOKEN_PATTERN = re.compile(r"[\u3400-\u9fff]+|[a-z0-9]+(?:[-_][a-z0-9]+)*\+*")
HAN_PHRASE = re.compile(r"[\u3400-\u9fff]{3,}")
DASHES = str.maketrans(dict.fromkeys("‐‑‒–—−", "-"))
DOI_PATTERN = re.compile(r"(?<![a-z0-9])10\.\d{4,9}/[a-z0-9._;()/:%+-]+")
ARXIV_PATTERN = re.compile(r"(?:arxiv\s*:\s*|arxiv\.org/(?:abs|pdf)/|10\.48550/arxiv\.)(\d{4}\.\d{4,5})(?:v\d+)?(?!\d)")
TITLE_LINE = re.compile(r"^(.+?)\s*\((?:19|20)\d{2}\)$")
COMMON_TERMS = {
    "什么", "怎么", "如何", "方法", "模型", "数据", "问题", "研究", "可以", "需要", "进行",
    "影响", "因素", "结果", "解释", "对于", "关于", "有关", "有什", "么用", "于计", "机有",
    "这个", "那个", "一下", "请问", "告诉", "介绍", "比较", "区别", "关系", "用途", "作用",
    "还有", "是否", "能否", "这是", "怎样", "基本", "一般", "想要",
    "a", "an", "the", "is", "are", "or", "and", "in", "of", "for", "to", "from",
    "what", "which", "why", "how", "can", "with", "by", "about", "please", "method", "model",
}
SYNONYMS = {
    "分割": ("勾出", "勾画", "描出", "描边", "掩膜", "像素轮廓", "标出边界", "逐像素", "segmentation", "segment"),
    "目标检测": ("病灶定位", "边界框", "矩形框", "框出", "object detection", "bounding box"),
    "图像分类": ("良恶性", "类型识别", "图像分级", "image classification"),
    "再生数": ("传播强度", "传给几个人", "传给多少人", "传染给几个人", "传染给多少人", "传染几个人",
             "reproduction number", "reproduction", "rt"),
    "时间序列预测": ("病例数预测", "发病趋势", "forecast", "forecasting", "arima", "time series"),
    "干预评估": ("干预", "政策", "停课", "口罩", "措施效果", "intervention"),
    "时空聚集": ("空间聚集", "热点区域", "高风险区域", "cluster", "spatial cluster"),
    "违约概率": ("还不上", "不还款", "无法还款", "不能按时还款", "还款风险", "拖欠还款",
             "拖欠贷款", "逾期还款", "还不起", "default probability", "probability of default", "credit default"),
    "借款人": ("贷款人", "贷款申请人", "放贷对象", "借贷客户", "borrower", "loan applicant"),
    "逻辑回归": ("logistic regression", "logit regression"),
    "前列腺": ("prostate",),
    "肝脏": ("liver", "hepatic"),
    "核磁共振": ("核磁影像", "核磁", "磁共振", "mri", "magnetic resonance imaging"),
    "三维分割": ("三维体分割", "体素分割", "体数据分割", "3d segmentation", "volumetric segmentation"),
    "季节性": ("季节规律", "季节效应", "seasonal", "seasonality"),
    "过度离散": ("过离散", "超离散", "overdispersion", "overdispersion in counts"),
    "病例报告延迟": ("迟报", "补报", "reporting delay", "nowcasting"),
    "异常检测": ("反常交易", "可疑交易", "交易异常", "anomaly detection", "fraud detection"),
    "风险传染": ("关联网络", "机构关系", "交易网络", "contagion"),
    "压力测试": ("极端情景", "情景分析", "stress test"),
}
CONCEPT_PATTERNS = {
    "三维分割": re.compile(r"(?:三维|体积|体数据|体素).{0,16}(?:分割|划分|勾画)|"
                       r"(?:分割|划分|勾画).{0,16}(?:三维|体数据|体素)"),
    "季节性": re.compile(r"(?:每年|每逢|每到).{0,10}(?:春|夏|秋|冬|月份|季度)"),
    "过度离散": re.compile(r"方差.{0,8}(?:大于|高于|超过).{0,8}(?:均值|期望|平均)"),
    "违约概率": re.compile(r"(?:贷款|借款|还款).{0,14}(?:拖欠|逾期)|(?:拖欠|逾期).{0,8}(?:贷款|借款|还款)"),
}
SEARCH_FIELDS = {
    "rationale": 1,
    "scenario": 3,
    "concept": 4,
    "method": 4,
    "entry_id": 6,
}
TOPIC_FIELDS = ("method", "concept", "scenario")
METHOD_PARTS = re.compile(r"[a-z0-9]+(?:[\s_-]+[a-z0-9]+)*\+*|[\u3400-\u9fff]{3,}")
BM25_K1 = 1.2
BM25_B = 0.55


def normalize_search_text(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().translate(DASHES).split())


@lru_cache(maxsize=1024)
def ascii_phrase_pattern(phrase):
    # Accept whitespace, hyphens, and joined forms between method components.
    pieces = re.split(r"[\s_-]+", phrase)
    separator = r"[\s_-]*" if len(pieces) <= 3 else r"[\s_-]+"
    expression = separator.join(re.escape(piece) for piece in pieces)
    return re.compile(r"(?<![a-z0-9+_-])" + expression + r"(?![a-z0-9+_-])")


def phrase_matches(normalized, phrase):
    return bool(phrase and (ascii_phrase_pattern(phrase).search(normalized) if phrase.isascii() else phrase in normalized))


@lru_cache(maxsize=1024)
def matched_concepts(normalized):
    concepts = {concept for concept, pattern in CONCEPT_PATTERNS.items() if pattern.search(normalized)}
    for concept, aliases in SYNONYMS.items():
        forms = (concept, *aliases)
        if any(phrase_matches(normalized, term) for term in forms):
            concepts.add(concept)
    return frozenset(concepts)


def paper_identifiers(text):
    return {
        *(match.group().rstrip(")];.,") for match in DOI_PATTERN.finditer(text)),
        *(f"10.48550/arxiv.{match[1]}" for match in ARXIV_PATTERN.finditer(text)),
    }


def entry_ids_in(normalized, entries):
    positions = []
    for entry in entries:
        entry_id = entry["entry_id"]
        match = ascii_phrase_pattern(normalize_search_text(entry_id)).search(normalized)
        if match:
            positions.append((match.start(), entry_id))
    return tuple(entry_id for _, entry_id in sorted(positions))


def paper_title_matches(normalized, evidence):
    for line in evidence.splitlines():
        match = TITLE_LINE.fullmatch(normalize_search_text(line))
        if match and len(match[1]) >= 12 and len(search_terms(match[1])) >= 2:
            if phrase_matches(normalized, match[1]):
                return True
    return False


def exact_source_entries(normalized, entries):
    """Prioritize record IDs and identifiers already present in stored evidence."""
    matched_ids = entry_ids_in(normalized, entries)
    if matched_ids:
        by_id = {entry["entry_id"]: entry for entry in entries}
        return [by_id[entry_id] for entry_id in matched_ids]
    identifiers = paper_identifiers(normalized)
    matches = []
    for entry in entries:
        evidence = entry["evidence"]
        if identifiers:
            if identifiers & paper_identifiers(normalize_search_text(evidence)):
                matches.append(entry)
        elif paper_title_matches(normalized, evidence):
            matches.append(entry)
    return matches


def search_terms(text):
    normalized = normalize_search_text(text)
    terms = set()
    for token in TOKEN_PATTERN.findall(normalized):
        if token.isascii():
            if not token.isdecimal():
                terms.add(token)
        elif len(token) == 1:
            terms.add(token)
        else:
            terms.update(token[i:i + 2] for i in range(len(token) - 1))
    return terms - COMMON_TERMS


def search(question, entries, limit=3):
    if limit <= 0:
        return []
    entries = list(entries)
    if not entries:
        return []
    folded = normalize_search_text(question)
    sources = exact_source_entries(folded, entries)
    if sources:
        return sources[:limit]
    ranked = ranked_entries(folded, entries)
    if not ranked:
        return []
    cutoff = ranked[0][0] * 0.35
    chosen = []
    seen_methods = set()
    for score, entry in ranked:
        if score < cutoff:
            break
        method = re.sub(r"[\s\-_/]+", "", normalize_search_text(entry["method"]))
        if method in seen_methods:
            continue
        chosen.append(entry)
        if method:
            seen_methods.add(method)
        if len(chosen) >= limit:
            break
    return chosen


def method_parts(normalized):
    return {part for part in METHOD_PARTS.findall(normalized) if (
        len(part) >= 3 and part not in COMMON_TERMS and not part.isdecimal()
    )}


def ranked_entries(folded, entries):
    """Score meaningful primary-field matches and re-rank with named methods and phrases."""
    terms = search_terms(folded)
    concepts = matched_concepts(folded)
    expanded_terms = {
        term for concept in concepts for term in search_terms(concept)
    }
    terms |= expanded_terms
    phrases = {phrase[i:i + 3] for phrase in HAN_PHRASE.findall(folded)
               for i in range(len(phrase) - 2)}

    # Weighted term frequencies let a field that contains a term several times
    # contribute more, while the field weights still keep method/concept ahead.
    documents = []
    for entry in entries:
        weighted = Counter()
        for field, weight in SEARCH_FIELDS.items():
            for term in search_terms(entry[field]):
                weighted[term] += weight
        documents.append(weighted)

    frequency = Counter(term for document in documents for term in document)
    relevance = {
        term: log(1 + (len(documents) - frequency[term] + 0.5)
                  / (frequency[term] + 0.5))
        * (1.4 if term in expanded_terms else 1)
        for term in terms
    }
    lengths = [sum(document.values()) for document in documents]
    average = (sum(lengths) / len(lengths) or 1) if lengths else 1

    ranked = []
    for entry, document, length in zip(entries, documents, lengths):
        matched = terms & document.keys()
        method, concept, scenario = (normalize_search_text(entry[field]) for field in TOPIC_FIELDS)
        focus = matched & (search_terms(method) | search_terms(concept))
        related = matched & search_terms(scenario)
        close_phrases = {phrase for phrase in phrases if phrase in concept or phrase in scenario}
        method_mentions = {name for name in method_parts(method) if phrase_matches(folded, name)}
        exact_method = len(method) >= 3 and phrase_matches(folded, method)
        exact_concept = len(concept) >= 2 and phrase_matches(folded, concept)
        overlap = concepts & matched_concepts(" ".join((concept, scenario)))
        if not (exact_method or exact_concept or method_mentions or close_phrases or overlap
                or len(focus | related) >= 2 or (focus | related) & expanded_terms
                or any(term.isascii() and len(term) >= 3 for term in focus)):
            continue
        norm = 1 - BM25_B + BM25_B * length / average
        score = sum(
            relevance[term] * document[term] * (BM25_K1 + 1)
            / (document[term] + BM25_K1 * norm)
            for term in matched
        )
        score += 0.5 * max(0, len(focus) - 1) + min(3, len(close_phrases)) * 0.7
        score += 2.5 * len(overlap) + 3.0 * len(overlap & CONCEPT_PATTERNS.keys())
        if exact_method:
            score += 8
        elif method_mentions:
            score += 3.5
        if exact_concept:
            score += 1.5
        ranked.append((score, entry))
    return sorted(ranked, key=lambda result: (-result[0], result[1]["entry_id"]))


def print_entry(entry, rank):
    print(f"\n{rank}. [{entry['entry_id']}] {entry['method']}  （{entry['case_name']}）")
    print(f"   研究场景  {entry['scenario']}")
    print(f"   关联概念  {entry['concept']}")
    print(f"   推荐依据  {entry['rationale']}")
    print(f"   适用条件  {entry['conditions']}")
    print(f"   局限与注意事项  {entry['limitations']}")
    print(f"   参考文献与证据\n{entry['evidence']}")
    print(f"   源表与原始行\n{entry['source_row']}")


def load_entries(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        return db.execute("""
            SELECT e.*, c.name AS case_name
            FROM knowledge_entries AS e
            JOIN cases AS c USING (case_code)
        """).fetchall()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", nargs="?", help="要检索的研究问题")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="SQLite 数据库文件路径")
    args = parser.parse_args()

    try:
        question = args.question if args.question is not None else input("请输入研究问题：")
    except (EOFError, KeyboardInterrupt):
        parser.exit(1, "\n未收到研究问题。\n")
    if not question.strip():
        parser.error("请输入研究问题。")

    try:
        entries = load_entries(args.db)
    except sqlite3.Error as error:
        parser.exit(1, f"读取数据库失败（{args.db}）：{error}\n")

    matches = search(question, entries)
    if matches:
        for rank, entry in enumerate(matches, 1):
            print_entry(entry, rank)
    else:
        print("知识库里没有检索到匹配条目。可以补充研究对象、数据类型或想得到的结果。")


if __name__ == "__main__":
    main()
