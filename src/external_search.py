"""Search public literature APIs when the local knowledge base has no sufficient answer."""

from concurrent.futures import ThreadPoolExecutor
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlsplit

from literature import DOI, WorkspaceError, article_record, fetch_records
from model_providers import ModelError, generate
from research_deliverables import public_data_passage
from search import normalize_search_text, search_terms


QUERY_PROMPT = (
    "你是科研文献检索助手。先判断用户输入是不是值得检索公开文献的专业问题。"
    "只排除问候、感谢、寒暄、纯数字、乱码、天气等日常闲聊。"
    "询问计算机、算法、统计、医学、金融、工程等专业概念、术语或方法时，"
    "即使只是“是什么”“有什么用”，也必须标记 research 为 true 并生成检索查询。"
    "只有当 research 为 true 时，才把问题转换成 1 至 3 个简洁的英文文献检索查询，"
    "保留研究对象、任务、方法和领域关键词。只输出 JSON："
    '{"research":true,"queries":["query one","query two"]}。'
    "如果不需要检索，输出 {\"research\":false,\"queries\":[]}。不要解释，不要输出代码块。"
)
TECHNICAL_HINT = re.compile(
    r"算法|模型|方法|统计|医学|影像|分割|金融|风险|计算机|数据|网络|预测|分类|回归|"
    r"优化|复杂度|编程|深度学习|机器学习|\b(?:bfs|dfs|prim|kruskal|dijkstra|"
    r"transformer|python|sql)\b",
    re.I,
)
PROVIDERS = ("OpenAlex", "Crossref", "arXiv")
PER_PROVIDER = 4
PER_PROVIDER_FILTERED = 12
MAX_RESULTS = 6
DOI_URL = re.compile(r"https?://(?:dx\.)?doi\.org/", re.I)
GRAPH_ALGORITHMS = {
    "breadth": ("breadth-first search", re.compile(
        r"(?<![a-z0-9])breadth(?:-first(?:[ -]+(?:search|traversal))?| first[ -]+(?:search|traversal))(?![a-z0-9])|"
        r"(?:广度|宽度)\s*优先(?:搜索|遍历|算法)?|广搜|宽搜"
    )),
    "best": ("best-first search", re.compile(
        r"(?<![a-z0-9])best(?:-first(?:[ -]+search)?| first[ -]+search)(?![a-z0-9])|"
        r"(?:最佳|最优)\s*优先(?:搜索|遍历|算法)?"
    )),
    "dijkstra": ("dijkstra", re.compile(r"\bdijkstra(?:['’]s)?\b|迪杰特斯拉|迪杰斯特拉|狄克斯特拉")),
}
BFS = re.compile(r"(?<![a-z0-9_-])bfs(?![a-z0-9_-])")
EXPANDED_BFS = re.compile(
    r"\bbfs\s*\(\s*([a-z]+(?:[ -]+[a-z]+){2})\s*\)|"
    r"\b([a-z]+(?:[ -]+[a-z]+){2})\s*\(\s*bfs\s*\)"
)
GRAPH_CONTEXT = re.compile(r"\b(?:graphs?|trees?|traversal|frontiers?|unweighted)\b|图论|图遍历|树遍历|无权图")
ROAD_INTENT = re.compile(r"交通路线|交通路网|道路(?:网|规划|路径)|公路|\b(?:road|street|highway|traffic|transportation)\b", re.I)
ROAD_EVIDENCE = re.compile(
    r"交通路线|交通路网|道路|公路|路网|\b(?:roads?|streets?|highways?|roadway|intersections?|bus routes?|"
    r"urban traffic|public trans(?:it|port)|transportation networks?)\b", re.I,
)
ROAD_GRAPH_TOPIC = re.compile(
    r"图论|图算法|最短(?:路|路径)|最小出行成本|路网(?:连通性|韧性)|交通(?:流量)?分配|"
    r"\b(?:graph.theor\w+|graph algorithms?|shortest paths?|minimum.cost path|traffic assignment|"
    r"network (?:connectivity|resilience|vulnerability))\b", re.I,
)
ROAD_GRAPH_EVIDENCE = re.compile(
    r"图论|最短(?:路|路径)|交通(?:流量)?分配|可达性|连通性|路网韧性|道路关键性|"
    r"\b(?:graph.theor\w+|shortest paths?|routing|accessibility|traffic assignment|connectivity|"
    r"resilience|vulnerability|critical (?:road|link|segment)|network flow)\b", re.I,
)


def road_graph_subject(text):
    return bool(ROAD_EVIDENCE.search(text) and ROAD_GRAPH_TOPIC.search(text))


def road_graph_source(source):
    text = f"{source.get('title', '')} {source.get('abstract') or ''}"
    return bool(ROAD_EVIDENCE.search(text) and ROAD_GRAPH_EVIDENCE.search(text))


APPLICATION_REQUEST = re.compile(
    r"实际(?:用|运用|使用|应用)|应用案例|(?:用|使用|运用).{0,42}解决|"
    r"\b(?:real.world|practical applications?|case studies|applied .{0,45} to solve)\b", re.I,
)
BFS_IMPLEMENTATION = re.compile(
    r"(?:^(?:an?\s+)?(?:(?:direction.optimizing|efficient|parallel|distributed|scalable|"
    r"gpu.based)\s+)+|\b(?:optimi[sz]ation of|parallelization of|parallelizing|accelerating|"
    r"parallel implementation of)\s+(?:the\s+)?)(?:breadth.first (?:search|traversal)|bfs)\b", re.I,
)
APPLICATION_VERB = re.compile(
    r"\b(?:us(?:e|ed|es|ing)|appl(?:y|ied|ies|ying)|employ(?:s|ed|ing)?|"
    r"perform(?:s|ed|ing)?|conduct(?:s|ed|ing)?|traverse(?:s|d)?|to (?:find|compute|locate|discover|identify|search|build|generate))\b"
    r"|使用|采用|运用|用于|应用于|通过.{0,35}(?:查找|求解|识别|定位|构建)", re.I,
)
BFS_BASELINE = re.compile(r"\b(?:bfs|breadth.first (?:search|traversal))\b\s+as\s+(?:a\s+)?(?:baseline|benchmark)\b", re.I)
POSSIBLE_APPLICATION = re.compile(
    r"\b(?:(?:can|could|may|might) be (?:used|applied|employed)|future works?|(?:intend|plan) to)\b"
    r"|可(?:以)?用于|未来.{0,12}(?:计划|将|拟)", re.I,
)
BINARY_BFS = re.compile(r"\bbinary breadth.first (?:search|traversal)\b|\bbbfs\b", re.I)


def graph_application_request(question):
    return bool(APPLICATION_REQUEST.search(question) and graph_topics(normalize_search_text(question)) == {"breadth"})


def graph_application_passage(article):
    """Conservative first-pass screen for a use of BFS described in the abstract."""
    title = normalize_search_text(article.get("title", ""))
    abstract = " ".join((article.get("abstract") or "").split())
    if BFS_IMPLEMENTATION.search(title) or BINARY_BFS.search(title + " " + normalize_search_text(abstract)):
        return ""
    for sentence in re.split(r"(?<=[.!?])\s+|(?<=\.)\s*(?=[A-Z][a-z])|(?<=[。！？])", abstract):
        folded = normalize_search_text(sentence)
        if (12 <= len(sentence) <= 480 and APPLICATION_VERB.search(sentence)
                and not POSSIBLE_APPLICATION.search(sentence) and not BFS_BASELINE.search(folded)
                and "breadth" in graph_topics(folded)):
            return sentence.strip()
    return ""


def explicit_graph_topics(text):
    return {key for key, (_, name) in GRAPH_ALGORITHMS.items() if name.search(text)}


def graph_topics(text, *, infer_bfs=True):
    topics = explicit_graph_topics(text)
    # Respect an explicit parenthetical expansion of the abbreviation.
    best = GRAPH_ALGORITHMS["best"][1]
    expanded = best.sub("best", text)
    stated_best = re.search(r"\bbfs\s*\(\s*best\s*\)|\bbest\s*\(\s*bfs\s*\)", expanded)
    other_expansion = any(
        [word[0] for word in re.split(r"[ -]+", before or after)] == ["b", "f", "s"]
        for before, after in EXPANDED_BFS.findall(text)
    )
    if infer_bfs and BFS.search(text) and not (stated_best or other_expansion):
        topics.add("breadth")
    return topics


def graph_queries(question, planned, topics):
    if not topics:
        return planned
    queries = []
    for key, (label, pattern) in GRAPH_ALGORITHMS.items():
        if key not in topics:
            continue
        fallback = normalize_search_text(question) if len(topics) == 1 else label
        text = next((text for text in map(normalize_search_text, planned)
                     if graph_topics(text) == {key}), fallback)
        text = pattern.sub(label, text)
        text = re.sub(r"(?:\bbfs\s*\(\s*" + re.escape(label) + r"\s*\)|"
                      + re.escape(label) + r"\s*\(\s*bfs\s*\))", label, text)
        if key == "breadth":
            text = BFS.sub(label, text)
        queries.append(text[:180] if label in text[:180] else label)
        if len(topics) == 1:
            queries.append(label)
    return list(dict.fromkeys(queries))


def article_graph_topics(article):
    title = normalize_search_text(article["title"])
    notes = normalize_search_text(" ".join([article.get("abstract") or "", *(article.get("topics") or [])]))
    graph_context = bool(GRAPH_CONTEXT.search(title + " " + notes))
    seen = graph_topics(title, infer_bfs=graph_context)
    if seen:
        return seen, True
    return graph_topics(notes, infer_bfs=graph_context), False


def parse_plan(text, fallback):
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S)
    start, end = text.find("{"), text.rfind("}")
    try:
        data = json.loads(text[start:end + 1]) if 0 <= start < end else {}
    except (ValueError, RecursionError):
        data = {}
    if isinstance(data, dict) and data.get("research") is False:
        return {"research": False, "queries": []}
    queries = []
    if isinstance(data, dict) and isinstance(data.get("queries"), list):
        for item in data["queries"]:
            if isinstance(item, str) and item.strip():
                queries.append(item.strip()[:180])
    return {
        "research": True,
        "queries": queries[:3] or [fallback[:180]],
    }


def parse_queries(text, fallback):
    return parse_plan(text, fallback)["queries"]


def looks_like_research(question):
    text = question.strip()
    if len(text) < 2:
        return False
    return bool(re.search(r"[a-z㐀-鿿]", text, re.I))


def query_terms(question, queries):
    terms = set()
    for text in [question] + queries:
        terms.update(
            term for term in search_terms(text)
            if len(term) >= 2 and re.fullmatch(r"[a-z0-9㐀-鿿-]+", term)
        )
    return terms


def score_article(article, terms):
    title = article.get("title", "").casefold()
    description = " ".join([article.get("abstract") or "", " ".join(article.get("topics") or [])]).casefold()
    score = 0
    for term in terms:
        if term.isascii():
            match = re.compile(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])").search
            score += 3 if match(title) else int(bool(match(description)))
        else:
            score += 3 if term in title else int(term in description)
    return score


def publication_year(article):
    year = str(article.get("year") or "").strip()
    return int(year) if re.fullmatch(r"[1-9]\d{3}", year) else 0


def year_matches(year, year_range):
    if not year_range:
        return True
    earliest, latest = year_range
    return bool(year and (earliest is None or year >= earliest) and (latest is None or year <= latest))


def work_key(article):
    doi = re.sub(r"^doi:\s*", "", str(article.get("doi") or "").strip(), flags=re.I)
    if DOI_URL.match(doi):
        doi = urlsplit(doi).path.lstrip("/")
    decoded = unquote(doi).casefold()
    if DOI.fullmatch(decoded):
        return "doi", decoded
    if DOI.fullmatch(doi):
        return "doi", doi.casefold()
    return "record", article.get("id")


def source_sort_key(item, prefer_recent):
    provider, article, relevance = item
    return (
        -publication_year(article) if prefer_recent else 0,
        -relevance,
        not bool((article.get("abstract") or "").strip()),
        -article.get("citation_count", 0),
        article["title"].casefold(),
        work_key(article),
        PROVIDERS.index(provider),
    )


def rank_sources(collected, terms, year_range, prefer_recent, graph_algorithms=(), *, road_domain=False, road_graph=False):
    by_work = {}
    for provider, article in collected:
        key = work_key(article)
        if not (key[1] and article.get("title") and article.get("url")
                and year_matches(publication_year(article), year_range)):
            continue
        if road_domain and not ROAD_EVIDENCE.search(f"{article['title']} {article.get('abstract') or ''}"):
            continue
        if road_graph and not road_graph_source(article):
            continue
        relevance = score_article(article, terms)
        if graph_algorithms:
            topics, in_title = article_graph_topics(article)
            if not topics.intersection(graph_algorithms):
                continue
            relevance += 6 if in_title else 2
        if relevance:
            by_work.setdefault(key, []).append((provider, article, relevance))

    best_per_work = (
        min(variants, key=lambda item: (
            not bool((item[1].get("abstract") or "").strip()), source_sort_key(item, prefer_recent)
        ))
        for variants in by_work.values()
    )
    ranked = sorted(best_per_work, key=lambda item: source_sort_key(item, prefer_recent))
    if len(graph_algorithms) < 2:
        return ranked
    represented = set()
    first_matches = []
    for item in ranked:
        topics, _ = article_graph_topics(item[1])
        if (topics & graph_algorithms) - represented:
            first_matches.append(item)
            represented.update(topics & graph_algorithms)
        if graph_algorithms <= represented:
            break
    return first_matches + [item for item in ranked if item not in first_matches]


def search_external_literature(question, profile, *, year_range=None, prefer_recent=False, force=False, public_data=False,
                               supporting=False):
    """Return public metadata, applying an optional inclusive publication-year range."""
    year_range = year_range if year_range and any(year is not None for year in year_range) else None
    result = {"research": False, "queries": [], "sources": [], "errors": [], "year_range": year_range}
    folded = normalize_search_text(question)
    topics = graph_topics(folded)
    if not (profile or force) or not looks_like_research(folded):
        return result
    fallback = question.strip()[:180]
    plan = {"research": True, "queries": [fallback]}
    if profile:
        try:
            plan_context = (question + "\n需要研究实际使用可公开取得的数据。请保留主题，一条查询加入 public dataset 或 open data。"
                            if public_data else question)
            raw_queries, _ = generate(profile, QUERY_PROMPT, plan_context)
            plan = parse_plan(raw_queries, fallback)
        except ModelError:
            pass
    if not plan["research"]:
        if not force and not topics and not TECHNICAL_HINT.search(question):
            return result
        plan = {"research": True, "queries": [fallback]}
    queries = graph_queries(question, plan["queries"], topics)
    applications = graph_application_request(question)
    road_domain = bool(topics == {"dijkstra"} and ROAD_INTENT.search(folded))
    road_graph = supporting and road_graph_subject(question)
    if road_domain:
        domain_queries = [query for query in queries if query.isascii() and ROAD_INTENT.search(query)]
        queries = list(dict.fromkeys([*domain_queries, "dijkstra shortest path road network routing",
                                      "dijkstra urban traffic route planning road intersections"]))[:2]
    if applications:
        planned_query = queries[0]
        if re.search(r"[㐀-鿿]", planned_query) or planned_query == "breadth-first search":
            planned_query = "breadth-first search shortest path network routing"
        queries = list(dict.fromkeys([
            "breadth-first search algorithm applied case study", planned_query,
        ]))
    if road_graph and not (road_domain or topics):
        # Keep the domain in every query even if translation or query planning drifts.
        queries = ["urban road network shortest path accessibility traffic assignment",
                   "urban road network connectivity resilience graph theory"]
    if public_data and not (applications or road_domain or topics):
        broad = queries[0]
        qualified = next((query for query in queries[1:] if re.search(r"\b(?:public|open)\b|公开|开放", query, re.I)), "")
        if not qualified and not re.search(r"\b(?:public dataset|open data)\b|公开数据", broad, re.I):
            qualified = f"{broad[:151].rstrip(' .，。')} public dataset"
        # Preserve a subject-only search even when the planner adds wording that one provider cannot match.
        queries = list(dict.fromkeys([broad, qualified or (queries[1] if len(queries) > 1 else broad), fallback]))
    terms = query_terms(question, queries)
    queries = queries[:(3 if public_data else 2)]
    jobs = [(provider, query) for query in queries for provider in PROVIDERS]
    collected = []
    errors = []
    limit = PER_PROVIDER_FILTERED if year_range or prefer_recent or applications or road_domain or road_graph or public_data else PER_PROVIDER
    with ThreadPoolExecutor(max_workers=3) as pool:
        # Submit in parallel, then consume in request order so ties and errors are stable.
        futures = [
            (provider, query, pool.submit(fetch_records, provider, query, limit,
                                          **({"year_range": year_range} if year_range else {})))
            for provider, query in jobs
        ]
        for provider, query, future in futures:
            try:
                records = future.result()
            except (WorkspaceError, HTTPError, URLError, OSError) as error:
                errors.append(f"{provider} / {query}：{error}"[:300])
                continue
            for raw in records[:limit]:
                article = article_record(provider, raw)
                if article:
                    collected.append((provider, article))
    ranked = rank_sources(collected, terms, year_range, prefer_recent, topics, road_domain=road_domain, road_graph=road_graph)
    if applications:
        ranked.sort(key=lambda item: not bool(graph_application_passage(item[1])))
    if public_data:
        # A match in the entire abstract is useful even if its evidence lies past the ordinary preview.
        ranked.sort(key=lambda item: not bool(public_data_passage(" ".join((item[1].get("abstract") or "").split()))))
    sources = []
    for index, (provider, article, _relevance) in enumerate(ranked[:MAX_RESULTS + (2 if public_data else 0)], 1):
        kind, identifier = work_key(article)
        url = article["url"]
        if kind == "doi" and DOI_URL.match(url):
            url = "https://doi.org/" + quote(identifier, safe="/")
        source = {
            "id": f"EXT-{index}",
            "title": article.get("title", ""),
            "authors": article.get("authors", ""),
            "year": article.get("year", ""),
            "venue": article.get("venue") or article.get("journal", ""),
            "doi": identifier if kind == "doi" else "",
            "url": url,
            "provider": provider,
            "abstract": (article.get("abstract") or "")[:(3000 if public_data else 1200)],
        }
        sources.append(source)
    result.update(research=True, queries=queries, sources=sources, errors=errors[:5])
    return result
