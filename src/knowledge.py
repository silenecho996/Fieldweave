"""Case presets, concept mappings, and evidence for the local prototype."""

from dataclasses import dataclass
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from search import (
    ascii_phrase_pattern, entry_ids_in, exact_source_entries, matched_concepts,
    normalize_search_text, phrase_matches, ranked_entries, search,
)
from study_constraints import PARTIAL_LABEL_CHANGE, SEGMENTATION, SPATIAL_ANNOTATION


CONFIG_PATH = Path(__file__).resolve().with_name("knowledge_config.json")


@dataclass(frozen=True)
class Mapping:
    keywords: tuple[str, ...]
    source: str
    target: str
    relation: str
    explanation: str
    entry_ids: tuple[str, ...]


@dataclass(frozen=True)
class CoverageTask:
    key: str
    label: str
    keywords: tuple[str, ...]
    target: int


def _config_text(value, label, *, optional=False):
    if value is None and optional:
        return ""
    if not isinstance(value, str) or not value.strip():
        raise RuntimeError(f"{CONFIG_PATH.name}：{label} 需要非空文本")
    return value.strip()


def _config_list(value, label):
    if not isinstance(value, list) or not value or not all(
        isinstance(item, str) and item.strip() for item in value
    ):
        raise RuntimeError(f"{CONFIG_PATH.name}：{label} 需要非空字符串列表")
    return tuple(item.strip() for item in value)


def load_config(path=CONFIG_PATH):
    """Load case presets and concept mappings from the editable JSON file."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise RuntimeError(f"无法读取 {path}：{error}") from error
    except ValueError as error:
        raise RuntimeError(f"{path} 不是有效的 JSON：{error}") from error
    if not isinstance(raw, dict) or not isinstance(raw.get("cases"), dict) \
            or not isinstance(raw.get("mappings"), dict):
        raise RuntimeError(f"{path} 需要包含 cases 和 mappings 两个对象")

    cases = {}
    for code, item in raw["cases"].items():
        if not isinstance(code, str) or not code.strip() or not isinstance(item, dict):
            raise RuntimeError(f"{path}：案例 {code!r} 格式不正确")
        entry = {
            "label": _config_text(item.get("label"), f"{code}.label"),
            "discipline": _config_text(item.get("discipline"), f"{code}.discipline", optional=True),
        }
        for mode in ("method", "concept"):
            if mode in item:
                entry[mode] = _config_text(item[mode], f"{code}.{mode}")
        cases[code] = entry

    paper_links = raw.get("paper_links", {})
    if not isinstance(paper_links, dict) or not all(
        isinstance(title, str) and title.strip() and isinstance(arxiv_id, str) and arxiv_id.strip()
        for title, arxiv_id in paper_links.items()
    ):
        raise RuntimeError(f"{path}：paper_links 需要标题到 arXiv 编号的映射")

    mappings = {}
    for code, items in raw["mappings"].items():
        if not isinstance(items, list):
            raise RuntimeError(f"{path}：{code} 的 mappings 需要列表")
        parsed = []
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                raise RuntimeError(f"{path}：{code}[{index}] 格式不正确")
            parsed.append(Mapping(
                _config_list(item.get("keywords"), f"{code}[{index}].keywords"),
                _config_text(item.get("source"), f"{code}[{index}].source"),
                _config_text(item.get("target"), f"{code}[{index}].target"),
                _config_text(item.get("relation"), f"{code}[{index}].relation"),
                _config_text(item.get("explanation"), f"{code}[{index}].explanation"),
                _config_list(item.get("entry_ids"), f"{code}[{index}].entry_ids"),
            ))
        mappings[code] = tuple(parsed)

    coverage_raw = raw.get("coverage", {})
    if not isinstance(coverage_raw, dict):
        raise RuntimeError(f"{path}：coverage 需要按案例组织的对象")
    coverage = {}
    for code, items in coverage_raw.items():
        if code not in cases:
            raise RuntimeError(f"{path}：coverage 中的案例 {code!r} 不在 cases 中")
        if not isinstance(items, list) or not items:
            raise RuntimeError(f"{path}：{code} 的 coverage 需要非空列表")
        parsed = []
        keys = set()
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                raise RuntimeError(f"{path}：{code}.coverage[{index}] 格式不正确")
            key = _config_text(item.get("key"), f"{code}.coverage[{index}].key")
            if key in keys:
                raise RuntimeError(f"{path}：{code}.coverage 的 key {key!r} 重复")
            keys.add(key)
            target = item.get("target", 1)
            if type(target) is not int or not 1 <= target <= 20:
                raise RuntimeError(f"{path}：{code}.coverage[{index}].target 需要 1 至 20 的整数")
            parsed.append(CoverageTask(
                key,
                _config_text(item.get("label"), f"{code}.coverage[{index}].label"),
                _config_list(item.get("keywords"), f"{code}.coverage[{index}].keywords"),
                target,
            ))
        coverage[code] = tuple(parsed)
    for code in cases:
        if code not in coverage:
            raise RuntimeError(f"{path}：coverage 缺少案例 {code!r} 的任务清单")
    return cases, mappings, paper_links, coverage


CASE_PRESETS, MAPPINGS, PAPER_LINKS, COVERAGE = load_config()


def mapping_matches(mapping, folded):
    """Return keywords present in the folded question; ASCII keywords match whole words."""
    return {
        keyword for keyword in mapping.keywords
        if phrase_matches(folded, normalize_search_text(keyword))
    }


# These can occur in ordinary questions about unrelated topics.
WEAK_MAPPING_KEYWORDS = {
    "新闻", "公告", "报告", "舆情", "情绪", "异常", "筛查", "检测", "位置", "定位",
    "轮廓", "像素", "勾画", "勾出", "标出", "三维", "3d", "体积", "资本", "团伙",
}


def mapping_score(mapping, folded):
    matches = mapping_matches(mapping, folded)
    strong = matches - WEAK_MAPPING_KEYWORDS
    if strong:
        return 5 + 2 * len(strong) + len(matches)
    concepts = matched_concepts(folded)
    target = matched_concepts(normalize_search_text(mapping.target))
    return (5 + len(matches)) if concepts & target else 0


SOURCE_URL = re.compile(r"https?://[^\s<>，。；、）】」』？！“”‘’《》]+")
METHOD_FIELDS = ("entry_id", "concept", "method", "scenario", "rationale", "conditions", "limitations")


def case_catalog(entries):
    cases = {}
    for entry in entries:
        code = entry["case_code"]
        if code not in cases:
            preset = CASE_PRESETS.get(code, {})
            cases[code] = {
                "code": code,
                "label": preset.get("label", entry["case_name"]),
                "discipline": preset.get("discipline", ""),
                "examples": {mode: preset[mode] for mode in ("method", "concept") if mode in preset},
                "count": 0,
            }
        cases[code]["count"] += 1
    order = list(CASE_PRESETS)
    return sorted(cases.values(), key=lambda case: (
        order.index(case["code"]) if case["code"] in order else len(order),
        case["code"],
    ))


COVERAGE_FIELDS = ("scenario", "concept", "method", "rationale", "conditions", "limitations")


def coverage_keyword_matches(keyword, text):
    keyword = keyword.casefold().strip()
    if not keyword:
        return False
    if keyword.isascii():
        return bool(re.search(r"(?<![a-z0-9])" + re.escape(keyword) + r"(?![a-z0-9])", text))
    return keyword in text


def coverage_value(entry, field):
    try:
        value = entry[field]
    except (KeyError, IndexError):
        value = ""
    return str(value or "")


def coverage_report(entries, case_code=None):
    """Count knowledge entries per research task and expose under-covered tasks."""
    grouped = {}
    for entry in entries:
        grouped.setdefault(entry["case_code"], []).append(entry)
    reports = []
    for code, preset in CASE_PRESETS.items():
        if case_code and code != case_code:
            continue
        tasks_config = COVERAGE.get(code, ())
        if not tasks_config:
            continue
        case_entries = grouped.get(code, [])
        texts = {
            entry["entry_id"]: " ".join(
                coverage_value(entry, field) for field in COVERAGE_FIELDS).casefold()
            for entry in case_entries
        }
        tasks = []
        for task in tasks_config:
            matched = sorted(
                entry["entry_id"] for entry in case_entries
                if any(coverage_keyword_matches(keyword, texts[entry["entry_id"]])
                       for keyword in task.keywords)
            )
            count = len(matched)
            gap = max(0, task.target - count)
            tasks.append({
                "key": task.key, "label": task.label, "count": count,
                "target": task.target, "gap": gap,
                "status": "gap" if count == 0 else ("thin" if gap else "covered"),
                "entry_ids": matched,
            })
        target_total = sum(task["target"] for task in tasks)
        covered_units = sum(min(task["count"], task["target"]) for task in tasks)
        reports.append({
            "code": code, "label": preset["label"],
            "discipline": preset.get("discipline", ""),
            "entries": len(case_entries), "tasks": tasks,
            "gaps": [task for task in tasks if task["gap"]],
            "covered": sum(1 for task in tasks if task["status"] == "covered"),
            "total": len(tasks),
            "coverage": round(covered_units / target_total, 3) if target_total else 0,
        })
    all_tasks = [task for report in reports for task in report["tasks"]]
    target_total = sum(task["target"] for task in all_tasks)
    return {
        "cases": reports,
        "totals": {
            "cases": len(reports),
            "entries": sum(report["entries"] for report in reports),
            "tasks": len(all_tasks),
            "gaps": sum(len(report["gaps"]) for report in reports),
            "coverage": round(
                sum(min(task["count"], task["target"]) for task in all_tasks)
                / target_total, 3) if target_total else 0,
        },
    }


def align_concepts(question, entries, case_code):
    by_id = {entry["entry_id"]: entry for entry in entries}
    folded = normalize_search_text(question)
    cited_ids = set(entry_ids_in(folded, by_id.values()))
    scored = []
    for order, mapping in enumerate(MAPPINGS.get(case_code, ())):
        if not all(entry_id in by_id for entry_id in mapping.entry_ids):
            continue
        cited = cited_ids.intersection(mapping.entry_ids)
        score = mapping_score(mapping, folded)
        if not cited and (cited_ids or not score):
            continue
        scored.append((-(score + 3 * len(cited)), order, mapping))
    scored.sort(key=lambda item: (item[0], item[1]))
    evidence = {}
    for _, _, mapping in scored:
        evidence.update((entry_id, by_id[entry_id]) for entry_id in mapping.entry_ids)
    mappings = [{
        "source": mapping.source,
        "target": mapping.target,
        "relation": mapping.relation,
        "explanation": mapping.explanation,
        "entry_ids": mapping.entry_ids,
    } for _, _, mapping in scored]
    return mappings, list(evidence.values())


def recommend(question, entries, limit=3, *, retain_order=False):
    matches = entries[:limit] if retain_order else search(question, entries, limit=limit)
    return [{field: entry[field] for field in METHOD_FIELDS} for entry in matches], matches


CONCEPT_INTENT = re.compile(
    r"对应|是什么|什么意思|有何区别|有什么区别|同一个|概念|区别|区分|检测还是.{0,8}分割|分割还是.{0,8}检测|"
    r"(?:够用吗|能满足吗)[？?，,。\s]*(?:模型|算法)(?:最后)?(?:要|应该)?(?:给我|输出)什么|\bwhat is\b|\bdifference\b", re.I,
)
METHOD_SELECTION = re.compile(r"(?:优先|首先|先)?推荐(?:哪(?:个|种|一类)|什么)(?:.{0,4})(?:方法|模型|算法)|"
                              r"首选(?:什么|哪(?:个|种))(?:.{0,4})(?:方法|模型|算法)")
CONTEXT_REFERENCE = re.compile(
    r"(?:^(?:那(?:么)?[，,:：\s]*)?(?:它(?:们)?(?:的|能|可|适|要|需|怎|有|是|和|与|对|$)|"
    r"(?:这(?:个|种|些|几[个种])|该|那[个种])(?:方[法案]|模型|算法|结果|选项|步骤|"
    r"论文|文献|结论|实验|思路|建议|指标|说法|回答|能|可|适|要|需|怎|有|是|和|与|对|$)|"
    r"上面|上述|其中|刚才[的说提]|前面[的说提]|前者|后者|前一条|上一个|上一版|"
    r"这(?:是|指)什么(?:意思)?[吗呢？?。!]*$))|"
    r"\b(?:what|how) about (?:it|them|that|this)\b|\b(?:how|why) (?:does|did|is) (?:it|that|this)\b|"
    r"\b(?:this|that|the previous|the other) (?:method|model|paper|approach)\b|"
    r"(?:^|[，,；;。？！?!])\s*(?:那\s*)?(?:你)?(?:(?:刚才|前面|上一轮|原来|之前)(?:提到|推荐|给出)?的|原)"
    r"(?:(?:验证|评估|抽样|回测|训练|测试|标注|分析|二维|三维|分割)\s*)?(?:建议|方案|方法|回答|做法|基线|筛查|排序|打分|设置)|"
    r"(?:和|跟|与|比起|相比于)\s*(?:原来(?:的)?|原|上一轮(?:的)?|刚才(?:的)?)(?:方案|方法|做法|建议)(?:比|相比|比较)?", re.I,
)
CONSTRAINT_CHANGE = re.compile(
    r"(?:^|[，,。？！?!])\s*(?:那[,，\s]*|现在)?\s*(?:如果|假如|要是|现在|改成|换成|只剩|新增|"
    r"缺少|缺失|少了|多了|拿不到)|(?:同样|其他|其余)条件(?:不变|一样)|"
    r"\b(?:what if|only have|now have|cannot obtain|same constraints)\b", re.I,
)
SHORT_FOLLOW_UP = re.compile(
    r"^(?:那(?:么)?[，,:：\s]*)?(?:请(?:问|你)?|能(?:不能|否)|可不可以|可以|能|想要|再)?\s*"
    r"(?:为什么(?:呢|这么做|这样)?|"
    r"(?:有(?:没有|什么|啥|哪些)|(?:什么|啥|哪些))?(?:局限(?:性)?|缺点|不足|适用条件|前提|替代方案)|"
    r"(?:数据|样本|标注)(?:需要|要用|要|得有)多少|实际效果(?:如何|怎样|怎么样)|"
    r"(?:需不需要|是否需要|需要|要)(?:多少|哪些|什么)(?:数据|样本|标注|输入|前提|条件)|"
    r"用(?:少量|更少|已有|现有)(?:数据|样本|标注)(?:可以吗|行吗|吗|呢)?|"
    r"(?:哪[个一种]|两者)(?:更好|更合适|更快|区别在哪|有什么区别)|"
    r"怎么(?:选|做|用|验证|评价|评估|比较)(?:呢|一下)?|"
    r"举(?:一个|个|几个)?(?:例子|示例)(?:看看|吗)?|"
    r"用表格(?:(?:比较|总结|整理|列出)(?:一下)?)?|整理成(?:表格|一张表)|"
    r"(?:整理|列出)(?:一下)?|"
    r"(?:用|换成)(?:表格|一张表)(?:展示|对比|比较)?|"
    r"(?:简单|简洁|简短|详细|具体|易懂)一点|换个说法|总结一下|"
    r"继续(?:比较|解释|分析|展开|补充)?|再(?:说|讲|解释|说明|分析|比较|简化|补充)一下|"
    r"why(?: is that)?|(?:(?:could|can) you )?(?:elaborate|explain|give (?:an|another) example|"
    r"summari[sz]e|make it (?:shorter|clearer|simpler)|put (?:it|them) in a table)|"
    r"which (?:is|works) better|what (?:data|labels|inputs) (?:does it need|are needed)|"
    r"(?:what |and )?if (?:i|we) (?:do(?: not|n't) have|have (?:few|limited|no)) (?:labels|samples|data))"
    r"\s*[吗呢么吧]?\s*[。！？.!?]*$", re.I,
)
CONDITION_FOLLOW_UP = re.compile(
    r"^(?:那(?:么)?[，,:：\s]*)?(?:"
    r"(?:没有|没|未)标注的(?:切片|像素|区域)(?:能|要|可以|该|是不是)|"
    r"如果\s*(?:我(?:们)?\s*)?只(?:有)?(?:一部分|部分|少量)(?:切片|图像)(?:有标注|被标注)|"
    r"如果\s*(?:我(?:们)?\s*)?(?:只有|有|缺少|没有)\s*"
    r"(?:(?:[一二两三四五六七八九十几百\d]+(?:个|张|份|条)?|少量|有限的?|一点|更多)\s*)?"
    r"(?:已标注(?:的)?样本|数据|样本|标注|图(?:片|像)?|标签|对照组)"
    r"\s*(?:呢|怎么办|该怎么做|还能用吗|可以吗)?[。！？.!?]*$)", re.I,
)
DATA_CONDITION_FOLLOW_UP = re.compile(
    r"^(?:那(?:么)?[，,\s]*)?(?:(?:如果|假如|要是|现在(?:发现)?|目前)[，,\s]*)?"
    r"(?:(?:我|我们)(?:手里|手头|目前)?\s*|(?:手里|手头)\s*)?"
    r"(?:只有|仅有|只剩|只拿到|只给了?|只标了?|没有|缺少|缺了|少了|多了|新增了|只能用|能拿到的只有)\s*"
    r"(?:[一二两三四五六七八九十几百\d]+\s*(?:个|张|份|条|个月|周|天|例)?|有限的?|少量|很少的?)?\s*"
    r"(?:(?:图像|照片|图|切片|病例|患者|设备|记录|区域|页|帧|样本|整图)级(?:别)?(?:的)?(?:标签|标注)|"
    r"(?:每张(?:图像|照片|切片)的(?:标签|标注)|哪些(?:图像|照片|切片)(?:可疑|有病灶))|"
    r"(?:训练|验证|测试|历史)?(?:时间序列|数据|样本|标签|标注|对照组)|"
    r"(?:未标注的)?(?:图像|切片|照片)|(?:人工|正例|部分|像素级|病例级)(?:标签|标注)|"
    r"(?:像素|时空|空间)?(?:分辨率|间距)|(?:边界框|轮廓|掩膜)(?:标注)?|比例尺)\s*"
    r"[，,。；;\s]*(?:(?:这样|那)?(?:该|还|我|我们|能|可以|应该|先|要|该先|要先|可以先|能先)*"
    r"(?:做哪一步|做什么|从哪一步开始|从哪开始|怎么办|怎么(?:开始|做|改|调整|验证|回测|评估|挑模型)|"
    r"如何(?:开始|做|调整|验证|评估)|怎么改原方案|还缺什么|够用|用原方案|做基线|呢)(?:吗|呢)?[。？！?!\s]*|[。？！?!\s]*)$"
    r"|^(?:and |what )?if (?:i|we) (?:only have|have only|do not have|lack) "
    r"(?:(?:a few|some|limited|fewer) )?(?:(?:image|slice|patient|record|object|frame)[ -]level )?"
    r"(?:samples|labels|annotations|data|controls|masks|bounding boxes|observations)"
    r"[,.?\s]*(?:(?:what (?:can|should) (?:i|we) do(?: first)?|how (?:do|should) (?:i|we) (?:start|adjust|proceed|test))\s*[.?!]*)?$", re.I,
)
TOPIC_RESET = re.compile(
    r"^(?:先(?:换|聊|问)|我们(?:换|聊))?\s*(?:换(?:个|一个)?话题|另(?:外)?(?:一个|个)问题|"
    r"说点别的|先问个别的|新问题|new topic\b|unrelated question\b|separate question\b)\s*[：:,，。]?", re.I,
)
HISTORY_RETURN = re.compile(
    r"^(?:(?:回到|接着聊|继续说)\s*(?:刚才|之前|前面|上次|先前)|"
    r"back to (?:the previous|our earlier|what (?:we|you)|that topic))", re.I,
)
SOURCE_FOLLOW_UP = re.compile(
    r"^(?:(?:再|继续)(?:找|搜|检索|推荐)(?:一下)?\s*(?:几篇|一些|更多|[一二两三四五六七八九十\d]+\s*篇)?\s*"
    r"(?:(?:相关|同类|新的?|最新|最近|更近|较新|近[一二两三四五六七八九十\d]+年|"
    r"(?:19|20)\d{2}\s*年(?:以来|以后|之后|起|到现在)?)(?:的)?\s*)?"
    r"(?:公开)?(?:论文|文献|研究)?|"
    r"(?:请)?(?:只|仅)?(?:给我|列出|提供|发我)?(?:原始论文|原论文|参考文献|文献|论文|来源|引用|原文)"
    r"(?:的)?(?:DOI|链接|原文链接|出处|和|与|、|/|\s)*|"
    r"(?:find|show me|look for) (?:some )?(?:more|newer|related) (?:papers|studies|sources))\s*[。！？，,.?!]*$",
    re.I,
)
BASIS_FOLLOW_UP = re.compile(
    r"^(?:那[，,\s]*)?(?:你(?:得出|得到|提出)(?:的)?(?:这些|这个|上述)(?:结论|判断|说法|建议)的)?"
    r"(?:(?:你(?:这[个条次](?:建议|说法|结论|回答))?|刚才|前面|上述|上面|这[个条项](?:建议|说法|结论))(?:的)?\s*)?"
    r"(?:依据(?:是什么|在哪|有哪些|有啥)|(?:有没有|有无|有什么|有哪些|有)(?:相关)?(?:论文依据|文献依据|论文支持|文献支持|依据|论文|文献)[吗么]?|"
    r"(?:请)?(?:给我(?:找)?|列出|提供)(?:几篇|[一二两三四五六七八九十\d]+篇|一些)?"
    r"(?:(?:能够|能|可以)?(?:支撑|支持|证明)(?:你的|这个|上述|这些)?(?:依据|建议|说法|结论|判断)?的|相关(?:的)?)?(?:论文|文献))"
    r"(?:[，,。？！?!\s]*(?:请)?(?:给我(?:找)?|列出|提供)(?:几篇|[一二两三四五六七八九十\d]+篇|一些)?"
    r"(?:(?:能够|能|可以)?(?:支撑|支持|证明)(?:你的|这个|上述|这些)?(?:依据|建议|说法|结论|判断)?的|相关(?:的)?)?(?:论文|文献))?"
    r"[。？！?!\s]*$|^(?:what (?:sources|papers|evidence) support (?:this|that|your (?:answer|recommendation))|"
    r"can you cite (?:some )?sources for (?:this|that))\s*[.?!]*$", re.I,
)
COURTESY = re.compile(
    r"^(?:(?:谢谢(?:你|了)?|感谢(?:你)?|明白了|知道了|懂了|收到|好的|好|thanks|thank you|ok(?:ay)?|got it)"
    r"[!！.,，。\s]*)+$", re.I,
)
ORDINAL = re.compile(
    r"第([一二三四五六七八九]|十|[1-9]\d?)(?:种|个|项|篇|条)(?![人天周月年次件颜色层])|"
    r"\b(?:(?:the\s+)?(first|second|third|fourth|fifth|sixth)\s+(?:one|option|method|paper|approach)"
    r"|the\s+(first|second|third|fourth|fifth|sixth)(?=\s*[,.?!]*$))\b",
    re.I,
)
ORDERED_ITEM = re.compile(r"(?m)^\s*(?:#{1,6}\s*)?(?:\*\*)?(\d{1,2})[.、)）]\s*(.+)$")
FIRST_TWO = re.compile(r"前两(?:种|项|条|个(?:方法|模型|选项|结果))|\bthe first two (?:ones|options|methods|papers)\b", re.I)
RELATIVE_ORDINAL = re.compile(r"前者|后者|\bthe (?:former|latter)\b", re.I)
CHINESE_ORDINALS = "一二三四五六七八九十"
ENGLISH_ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth")
ORDINAL_FOLLOW_UP = re.compile(
    r"(?:方[法案]|模型|选项|条目|文献|论文|原文|来源|数据|前提|适用|限制|局限|有什么|怎么样|"
    r"是什么|什么意思|靠谱吗|合适|详细|对比|比较|解释|怎么(?:做|选|用)|\b(?:why|what|how|"
    r"limits?|data|sources?|compare|use|better)\b)", re.I,
)
NAMED_FOLLOW_UP = re.compile(
    r"^(?:那(?:么)?|(?:what|how) about|(?:用表格)?比较|再(?:说说|找|检索)|继续(?:说|比较|找|检索))", re.I,
)


@dataclass(frozen=True)
class DialogueScope:
    case: str
    mode: str
    query: str
    turns_back: int = 0
    focus_ids: tuple = ()
    ambiguous_ordinal: bool = False

    def routing_tuple(self):
        return self.case, self.mode, self.query


def prior_answer(question, recent):
    if TOPIC_RESET.search(question) or COURTESY.fullmatch(question.strip()):
        return None
    explicit_return = HISTORY_RETURN.search(question)
    for offset, turn in enumerate(reversed(recent[-6:]), 1):
        response = turn.get("response") or {}
        if (turn.get("error") or COURTESY.fullmatch(turn.get("question", "").strip())
                or response.get("source") == "conversation"):
            continue
        if explicit_return and not (response.get("results") or response.get("external_sources")):
            continue
        earlier_question = turn.get("question", "")
        changed_segmentation_labels = (PARTIAL_LABEL_CHANGE.search(question)
                                       and SEGMENTATION.search(earlier_question)
                                       and SPATIAL_ANNOTATION.search(earlier_question))
        if explicit_return or changed_segmentation_labels or refers_to_answer(question, response):
            return offset, turn, response
        break
    return None


def refers_to_answer(question, response):
    if any(pattern.search(question) for pattern in (
        SHORT_FOLLOW_UP, CONTEXT_REFERENCE, CONDITION_FOLLOW_UP, DATA_CONDITION_FOLLOW_UP,
        SOURCE_FOLLOW_UP, BASIS_FOLLOW_UP, FIRST_TWO, RELATIVE_ORDINAL
    )):
        return True
    ordinals = list(ORDINAL.finditer(question))
    if ordinals and (ORDINAL_FOLLOW_UP.search(question) or not question[ordinals[-1].end():].strip(" ？，。?!呢吗")):
        return True
    results = response.get("results") or []
    return bool(NAMED_FOLLOW_UP.search(question) and result_names_in(question, results))


def evidence_ids(item):
    entry_id = item.get("entry_id")
    return (entry_id,) if entry_id else tuple(item.get("entry_ids", ()))


def evidence_name(item):
    return item.get("method") or item.get("target") or item.get("source") or ""


def result_names_in(text, results):
    folded = normalize_search_text(text)
    mentions = []
    for item in results:
        name = normalize_search_text(evidence_name(item))
        short = re.sub(r"\s*(?:模型|算法|方法|框架)$", "", name) if item.get("method") else name
        for candidate in dict.fromkeys((name, short)):
            if not candidate:
                continue
            pattern = ascii_phrase_pattern(candidate) if candidate.isascii() else re.compile(re.escape(candidate))
            if match := pattern.search(folded):
                mentions.append((match.start(), match.end(), item))
                break
    return [
        item for start, end, item in sorted(mentions, key=lambda mention: mention[:2])
        if not any(left <= start and end <= right and (left, right) != (start, end)
                   for left, right, _ in mentions)
    ]


def requested_ordinals(question):
    positions = [(match.start(), (1, 2)) for match in FIRST_TWO.finditer(question)]
    for match in ORDINAL.finditer(question):
        cn, en, standalone_en = match.groups()
        index = int(cn) if cn and cn.isascii() else (
            CHINESE_ORDINALS.index(cn) + 1 if cn else ENGLISH_ORDINALS.index((en or standalone_en).lower()) + 1
        )
        positions.append((match.start(), (index,)))
    for match in RELATIVE_ORDINAL.finditer(question):
        positions.append((match.start(), (1 if match[0].casefold() in {"前者", "the former"} else 2,)))
    return tuple(dict.fromkeys(index for _, indexes in sorted(positions) for index in indexes))


def visible_results_in(text, results):
    folded = normalize_search_text(text)
    mentions = result_names_in(text, results)
    for item in results:
        if any(phrase_matches(folded, normalize_search_text(entry_id)) for entry_id in evidence_ids(item)):
            if item not in mentions:
                mentions.append(item)
    return mentions


def ordinal_focus(question, response, results):
    ordinals = requested_ordinals(question)
    relative = RELATIVE_ORDINAL.search(question)
    if not ordinals:
        return ()
    if response.get("source") == "local":
        numbered = {index: evidence_ids(item) for index, item in enumerate(results, 1)}
    else:
        numbered = {}
        ambiguous = set()
        answer = response.get("answer") or ""
        lines = ORDERED_ITEM.findall(answer)
        for number, line in lines:
            index = int(number)
            matched = visible_results_in(line, results)
            if len(matched) == 1 and evidence_ids(matched[0]):
                ids = evidence_ids(matched[0])
                if index in numbered and numbered[index] != ids:
                    ambiguous.add(index)
                numbered[index] = ids
            else:
                ambiguous.add(index)
        if not lines:
            visible = visible_results_in(answer, results)
            if len(visible) == 1:
                numbered[1] = evidence_ids(visible[0])
        for index in ambiguous:
            numbered.pop(index, None)
    if (relative and set(numbered) != {1, 2}) or any(not numbered.get(index) for index in ordinals):
        return ()
    return tuple(dict.fromkeys(entry_id for index in ordinals for entry_id in numbered[index]))


def contextual_scope(question, entries, anchor):
    if not anchor:
        return None
    offset, previous, response = anchor
    case = response.get("retrieval_case") or previous.get("caseCode")
    results = response.get("results") or []
    mode = response.get("mode")
    active_ids = {entry["entry_id"] for entry in entries if entry["case_code"] == case}
    if not results or not active_ids or mode not in ("concept", "method"):
        return None
    folded = normalize_search_text(question)
    explicit_ids = entry_ids_in(folded, (entry for entry in entries if entry["case_code"] == case))
    named = tuple(entry_id for item in result_names_in(question, results)
                  for entry_id in evidence_ids(item))
    ordinals = requested_ordinals(question)
    ordered = ordinal_focus(question, response, results) if ordinals and not explicit_ids else ()
    if ordinals and not explicit_ids and (
        any(entry_id not in active_ids for entry_id in ordered)
        or (ordered and named and set(named).isdisjoint(ordered))
    ):
        return DialogueScope(case, mode, question, offset, ambiguous_ordinal=True)
    context = response.get("context")
    remembered = context.get("focus_ids") if isinstance(context, dict) and not ordinals else None
    previous_named = ()
    if mode == "method" and not ordinals and CONSTRAINT_CHANGE.search(question):
        previous_named = tuple(dict.fromkeys(entry_id for item in result_names_in(previous.get("question", ""), results)
                                            for entry_id in evidence_ids(item)))
    focus_ids = tuple(dict.fromkeys(entry_id for entry_id in (
        explicit_ids or ordered or (named if not ordinals or len(ordinals) == 1 else ())
        or (remembered if isinstance(remembered, list) else ())
        or (previous_named if len(previous_named) == 1 else ())
    ) if isinstance(entry_id, str) and entry_id in active_ids))
    if ordinals and not focus_ids:
        return DialogueScope(case, mode, question, offset, ambiguous_ordinal=True)
    anchors = [evidence_name(item) for item in results]
    if focus_ids:
        query = " ".join(f"[{entry_id}]" for entry_id in focus_ids) + "\n" + question
    else:
        query = "\n".join((previous.get("question", ""), " ".join(filter(None, anchors))[:360], question))
    return DialogueScope(case, mode, query, offset, focus_ids)


def follow_up_scope(question, entries, recent):
    scope = contextual_scope(question, entries, prior_answer(question, recent))
    return scope.routing_tuple() if scope and not scope.ambiguous_ordinal else None


def automatic_scope(question, entries, preferred, recent):
    scope = dialogue_scope(question, entries, preferred, recent)
    return scope.routing_tuple() if scope else None


def dialogue_scope(question, entries, preferred, recent):
    entries = list(entries)
    inherited = contextual_scope(question, entries, prior_answer(question, recent))
    folded = normalize_search_text(question)
    sources = exact_source_entries(folded, entries)
    if sources:
        case = sources[0]["case_code"]
        if inherited and inherited.case == case and inherited.focus_ids:
            return inherited
        return DialogueScope(case, "method", question)

    scores = {}
    for score, entry in ranked_entries(folded, entries):
        if score < 4.5:
            break
        scores.setdefault(entry["case_code"], score)
    for code in {entry["case_code"] for entry in entries}:
        for mapping in MAPPINGS.get(code, ()):
            score = mapping_score(mapping, folded)
            if score:
                scores[code] = max(score, scores.get(code, 0))
    scores = {code: score for code, score in scores.items() if has_topic_context(code, folded)}
    if scores:
        case = max(scores, key=lambda code: (scores[code], code == (inherited.case if inherited else preferred), code))
        if inherited and (case == inherited.case or scores[case] < 6):
            return inherited
        concept = CONCEPT_INTENT.search(question) and not METHOD_SELECTION.search(question)
        return DialogueScope(case, "concept" if concept else "method", question)
    return inherited


SHARED_TOPIC_TERMS = {
    "FIN": ("压力测试", "stress test", "var"),
    "EPI": ("时间序列预测", "季节性", "过度离散"),
}
CASE_CONTEXT_TERMS = {
    "FIN": ("金融", "市场", "银行", "资本", "贷款", "信用", "风险价值", "风险管理", "投资",
            "交易", "证券", "流动性", "资金", "finance", "bank", "financial",
            "market", "credit", "portfolio", "value at risk", "garch"),
    "EPI": ("公共卫生", "流行病", "疫情", "病例", "发病", "传染病", "健康", "报告延迟", "泊松回归",
            "负二项回归", "public health", "incidence", "epidemic", "arima", "sarima", "epiestim"),
}


def has_topic_context(case_code, folded):
    shared = SHARED_TOPIC_TERMS.get(case_code, ())
    if not shared:
        return True
    concepts = matched_concepts(folded)
    ambiguous = any(term in concepts or phrase_matches(folded, term) for term in shared)
    return not ambiguous or any(phrase_matches(folded, term) for term in CASE_CONTEXT_TERMS[case_code])


def reference(entry):
    evidence = entry["evidence"].strip()
    links = []
    for match in SOURCE_URL.finditer(evidence):
        url = match[0].rstrip("。，；、）】。")
        try:
            parsed = urlsplit(url)
        except ValueError:
            continue
        if parsed.hostname and not parsed.username and url not in links:
            links.append(url)
    return {"entry_id": entry["entry_id"], "text": evidence, "links": links}
