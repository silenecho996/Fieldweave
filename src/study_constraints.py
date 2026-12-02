"""Constraints that carry across fields in a research-design question."""

from dataclasses import dataclass
import re


DATA_BOUNDARY = (
    "只把用户明确给出的字段、标签和数据来源当成已知。将缺失或有歧义的条件单独列出，"
    "分别给出目前可做的事和补齐条件后的下一步。观测缺失、未标注、无事件是不同状态。"
    "先判断目标是描述、预测、定位、测量还是因果效应，再检查推荐方法所需的最低条件。"
    "迁移方法时，区分源领域研究结论、可迁移的原理，以及为目标领域提出的待验证方案。"
)

CAUSAL_TARGET = re.compile(
    r"因果|(?:有没有|是否|能否|能不能|会不会|有无)(?:实际)?(?:提高|降低|改善|减少|增加|造成|导致|促进|影响|效果)|"
    r"\b(?:causal|causality|treatment effect|impact evaluation|whether .{0,70} (?:improves|reduces|causes))\b", re.I,
)
ASSIGNMENT = re.compile(
    r"自愿|选择偏差|报名|参加者|未参加|随机分配|分配规则|对照组|干预|处理组|实验组|分数线|门槛|"
    r"\b(?:self.select\w*|voluntary|opt.in|random assign\w*|treatment (?:group|status)|control group|intervention|cutoff)\b", re.I,
)
STUDY_DATA = re.compile(r"只有|仅有|我有|我们有|数据|记录|哪些证据|还缺|比较|预测|\b(?:data|records|evidence|prediction|compare)\b", re.I)
SPATIAL_ANNOTATION = re.compile(r"切片|图像|照片|扫描件|画框|边界框|掩膜|轮廓|像素|分割|\b(?:slices?|images?|bounding box|masks?|segmentation)\b", re.I)
RESTRICTED_ANNOTATION = re.compile(r"只(?:有|标|给|记录|知道)|仅(?:有|标|给)|没(?:有)?(?:画框|标注|掩膜|轮廓)|未标注|正例|\b(?:only|unlabelled|unlabeled|positive.only)\b", re.I)
ANNOTATION_TASK = re.compile(r"标注|标签|编号|画框|轮廓|分割|定位|筛查|检测|面积|体积|\b(?:labels?|annotat\w*|bounding box|segment\w*|area|volume)\b", re.I)
ANNOTATION_DECISION = re.compile(r"区分|比较|分别|能(?:做|用|支持|训练|评估|验证|估计)|可疑|正例|标了|没(?:有)?画框|量.{0,8}面积|\b(?:compare|distinguish|what can|area)\b", re.I)
AREA = re.compile(r"面积|\barea\b", re.I)
CALIBRATED_SLICE = re.compile(r"切片|断层|CT\b|MRI\b|\b(?:tomograph\w*|slice)\b", re.I)
TRANSFER_REQUEST = re.compile(r"借用|借鉴|借助|照搬|移植|跨领域|(?:把|将|沿用)[^。！？\n]{0,55}(?:用于|用到|应用到|迁移|来|放到)|\b(?:adapt|transfer|borrow|repurpose)\b", re.I)
DESIGN_REQUEST = re.compile(r"怎么(?:设计|搭建|做|调整|选择|起步|入手)|如何(?:设计|落地|做|调整|开始)|从哪.{0,8}(?:着手|开始|入手)|初版|做一套|研究方案|验证方案|\b(?:prototype|design|first version|baseline|evaluation plan|where to start)\b", re.I)
PROTOTYPE_REQUEST = re.compile(r"(?:设计|做|搭(?:建)?|落地|试做|试跑)[^。！？\n]{0,18}(?:初版|原型|第一版|试点)|\b(?:design|build|plan)\b[^.?!\n]{0,45}\b(?:prototype|first version|pilot)\b", re.I)
OPERATIONAL_REQUEST = re.compile(
    r"(?:从哪.{0,8}(?:开始|着手|入手)|怎么(?:起步|着手|搭建)|怎么.{0,8}试跑|"
    r"(?:给|写|列|设计|制定)[^。！？\n]{0,28}(?:工作流|流程|方案|步骤|试点|基线)|"
    r"\b(?:where (?:do I|should we) start|how (?:do|should) (?:we|I) start|"
    r"(?:draft|design|outline|propose|give)\b[^.?!\n]{0,50}\b(?:workflow|protocol|pilot|implementation plan)))", re.I,
)
DESIGN_REVISION = re.compile(r"怎么(?:改|调整|验证|检验)|改哪一步|如何(?:改进|调整|验证)|\b(?:how (?:should|can) (?:i|we) (?:adjust|revise|test)|what (?:would|should) change)\b", re.I)
OBSERVATION_CONSTRAINT = re.compile(r"只有|仅有|手头|手里|我有|我们有|目前有|现有|缺乏|缺少|原图|记录|确认|每天|\b(?:we have|i have|only|limited|records?|labels?)\b", re.I)
MEASUREMENT_COMPARISON = re.compile(r"区别|区分|比较|分别|能(?:比较|说明|代表|推断|估计|回答)|能得出|(?:是否|可以|能不能|能否|可不可以).{0,22}(?:代替|替代|代表|反映|当作|看成|叫作|这样估)|\b(?:distinguish|compare|proxy|stand in for|infer|tell us|pass for)\b", re.I)
MEASUREMENT_LIMIT = re.compile(r"只(?:有|统计|记录|知道|测到)|仅(?:有|记录|能)|现有数据|还缺|需要补|没有|无法|\b(?:only|what (?:else|additional)|missing|without)\b", re.I)
EVENT_COUNT = re.compile(r"次数|事件数|计数|打点(?:数|量)|条数|笔数|频次|访问量|点击量|\b(?:event count|detections?|pings?|transactions?|visits?|calls?)\b", re.I)
COUNT_TARGET = re.compile(r"个体数|物种数|种类数|用户数|人数|访客数|独立访客|来访规模|设备数|独立设备|唯一标识|去重|活跃人数|(?:人|居民|学生|顾客|患者|动物)数量|有多少人|实际数量|\b(?:unique (?:people|visitors|devices|users)|abundance|species richness|individuals?)\b", re.I)
PROXY_QUESTION = re.compile(r"(?:拿|用|把|将)[^。！？\n]{0,66}(?:代替|替代|当作|看成|代表|叫作|用作|作为.{0,12}(?:代理|指标))|\b(?:proxy for|stand in for|treat .{1,40} as|substitute .{1,40} for)\b", re.I)
ACOUSTIC_SAMPLING = re.compile(r"录音|鸣叫|鸟叫|\b(?:recordings?|bird calls?|acoustic)\b", re.I)
MISSED_CASES = re.compile(r"漏(?:掉|报|检|判)|遗漏|没(?:被)?(?:筛中|查到)|召回|\b(?:miss(?:ed|es)?|false negatives?|recall)\b", re.I)


def study_focus(question):
    if CAUSAL_TARGET.search(question) and ASSIGNMENT.search(question) and STUDY_DATA.search(question):
        return "causal"
    if (SPATIAL_ANNOTATION.search(question) and RESTRICTED_ANNOTATION.search(question)
            and ANNOTATION_TASK.search(question) and ANNOTATION_DECISION.search(question)):
        return "annotation"
    if (MEASUREMENT_LIMIT.search(question) and (MEASUREMENT_COMPARISON.search(question) or PROXY_QUESTION.search(question))
            and (EVENT_COUNT.search(question) and COUNT_TARGET.search(question) or PROXY_QUESTION.search(question))):
        return "measurement"
    if (TRANSFER_REQUEST.search(question) and DESIGN_REQUEST.search(question)
            or (PROTOTYPE_REQUEST.search(question) or OPERATIONAL_REQUEST.search(question))
            and OBSERVATION_CONSTRAINT.search(question)):
        return "transfer"
    return ""


PREREQUISITES = {
    "causal": (
        "先并排回答预测与因果效应。检查有没有每个对象的实际参加或处理状态，并区分日常出勤与干预出勤。"
        "缺状态时无法分组，缺对照或识别假设时只能报告关联或描述。优先使用干预前协变量。"
        "如提匹配，说明仍受未测混杂影响。如提断点，说明分配确实在已知门槛处跳变；候补名单不能单独证明该条件。"
        "说明随机分配或可核实的分配机制可以补什么证据。"
    ),
    "annotation": (
        "逐项写分类或筛查、定位、分割要用的输入、标签和输出。只标出的正例或编号是已知信息；其余未标记状态未知。"
        "确认负例后才能据此训练常规二分类或评估特异度。测试按独立对象分开。"
        "面积需要区域掩膜和可靠的物理比例。已标定的断层切片可用两个面内像素间距；普通照片的透视或曲面会使比例变化，应先标定或矫正。"
        "只在涉及体积时讨论厚度或跨层间距。"
        "仅清单编号时也要区分是否能访问对应原图。"
    ),
    "transfer": (
        "指出被迁移的是哪个机制，并写清源任务、目标任务、输入、输出及其差异。"
        "给一个能试跑的起步方式和一个可检验的对照，避免预设需要任意数量的样本。"
        "按独立对象或批次划分，不把未标注对象当负例。目标领域的误报、漏检和效果需要目标场景独立验证。"
    ),
    "measurement": (
        "先把实际记录的变量和研究真正想测的量并排写清。说明现有数据直接支持哪种比较、"
        "什么时候可作为代理，以及如何用额外观测校验这个代理。"
        "问计数时考虑记录覆盖、观测机会、重复与漏记；类别数需要类别标签，独立对象数需要可靠去重或专门的抽样设计。"
        "零次识别只描述记录，探测可能漏记。只回答用户所问的量，不另外补一套无关指标。"
    ),
}


def prerequisite_summary(focus, question):
    """A short data boundary that survives a provider failure and remains visible above generated advice."""
    if focus == "causal":
        return ("预测回答会出现什么结果，因果评估回答参加或接受某项干预改变了多少结果。"
                "先确认是否记录了每个对象的实际参加状态；如果没有，就不能比较参加组和未参加组。")
    if focus == "measurement" and EVENT_COUNT.search(question):
        return "零次识别表示本次记录没有识别到事件。真实事件是否发生，还受采样覆盖与识别漏检影响。"
    if focus == "annotation":
        text = "如果只记录了被标为可疑或阳性的对象，未标记对象的状态仍然未知。"
        if AREA.search(question) and CALIBRATED_SLICE.search(question):
            text += "单层物理面积由掩膜像素数乘两个面内像素间距得到。层厚和层间距用于跨层体积估算。"
        elif AREA.search(question):
            text += "物理面积还需可核对的比例尺或图像标定。拍摄有透视时，先校正后再按比例换算。"
        return text
    return ""


def study_fallback(focus, question):
    if focus == "causal":
        return ("- **现有数据**　能描述结果、变化及变量之间的关联。拿到实际参加记录后，可以用干预前数据"
                "比较两组的结果或变化，但自愿参加造成的未测差异仍可能存在。干预后的出勤不能直接当成干预前控制变量。\n"
                "- **还需的证据**　实际参加或分配记录、可比较的对照组、干预前的混杂变量。若有随机分配，可按分配评估；"
                "只有记录表明某个明确门槛改变了获得干预的机会时，才考虑断点设计。")
    if focus == "annotation":
        result = ("- **筛查或分类**　输入原图，输出整张图或切片的类别或可疑分数。若仅标了可疑样本，先核对原图对应关系，"
                  "再确认一批阴性样本用于常规二分类及独立评估。\n"
                  "- **检测**　输出位置或边界框。常规监督训练和检验需要对应的框标注。\n"
                  "- **分割**　输出像素或体素区域。需要统一边界定义，并准备轮廓或区域掩膜以核对边界。"
                  "验证时按整位患者、物品或图像来源分组切分。")
        if AREA.search(question) and CALIBRATED_SLICE.search(question):
            result += "\n- **量面积**　补目标轮廓与原图的面内像素间距，确认掩膜坐标和原图一致，再换算成平方单位。"
        elif AREA.search(question):
            result += "\n- **量面积**　补目标轮廓和适用的比例尺或拍摄标定。没有物理标定时，先报告像素面积或画面覆盖比例。"
        return result
    if focus == "measurement":
        if ACOUSTIC_SAMPLING.search(question):
            return ("- **叫声次数**　每段录音里识别到的鸣叫事件数。先核对录音时长，按单位时间比较，并尽量匹配时段、设备和背景噪声。"
                    "只有时间戳时，先核实它是否包含起止时间。\n"
                    "- **物种数**　要给叫声标注物种，才可按林地统计识别到的物种数。比较真实丰富度还需统一采样努力，并考虑不同物种被录到的概率。\n"
                    "- **个体数**　一只鸟可以叫多次，也有鸟没有发声。要估计个体数，需要能区分个体的记录，"
                    "或另做带重复观测、距离等信息的调查，根据采样设计估计探测概率。")
        if EVENT_COUNT.search(question) and COUNT_TARGET.search(question):
            return ("- **记录次数**　可以比较实际记录到的事件数。观察时长、覆盖范围或记录机会不同时，先统一这些条件，再比较事件率。\n"
                    "- **独立对象数**　同一对象的多次记录要去重，未产生记录的对象可能完全漏掉。需要可靠的对象标识或单独的抽样设计。")
        return ("- **现有数据能回答的**　先按一致的单位、时段和采样条件比较记录里的变量，并报告缺测或覆盖不足。\n"
                "- **要把它用于另一个判断**　明确目标量的定义，再补一批独立、可对照的实测记录。用相同对象和时段对齐两种数据，"
                "核对什么时候判断一致、什么时候分歧。在完成对照之前，结果只描述已记录的变量。")
    if SPATIAL_ANNOTATION.search(question) and re.search(r"筛查|异常|缺陷|划痕|\b(?:anomaly|defects?|screening)\b", question, re.I):
        return ("1. **先做图像级筛查**　从原图中补核一批确认正常的样本。用确认正常的参考图像给每张新图打异常分、生成复核清单。"
                "未检查的图像保留未知状态；已有少量确认异常可帮助核查排序。\n"
                "2. **留出独立测试**　同一物件、地点或连续拍摄批次放在同一集合。"
                "在同一测试清单上与简单基线比较，记录光照、角度、设备等拍摄条件，再分组查看哪些条件易产生误报。\n"
                "3. **汇报实际复核结果**　报确认命中、误报和无法判定的数量。从未入选的图片抽查，才能了解遗漏；"
                "抽查不足时先汇报预算内命中数和局限。")
    return ("1. **先定义试跑结果**　以目标领域的独立对象为单位，输出可核对的分数、排序或预测。"
            "如果只有少量人工确认的异常，先补核一批正常样本，未检查的样本保留未知状态。\n"
            "2. **搭一个基线**　按独立对象或批次划分。用确认适用的样本跑一版原方法，在留出的同一批目标场景数据上和简单基线比较。\n"
            "3. **安排复核**　记录确认命中、误报和无法判定的数量。只核查入选样本时，另外抽查未入选样本，才能了解遗漏。")


BUDGET = re.compile(
    r"(每(?:天|周|月|批|日|班次|轮))[^，。！？\n]{0,30}?(?:复核|检查|抽查|审核|审阅|标注)\s*"
    r"([1-9]\d{0,5})\s*(笔|条|个|份|张|页|例|件|项)",
)


@dataclass(frozen=True)
class ReviewBudget:
    period: str
    count: int
    unit: str

    def summary(self):
        return (f"**复核上限**　{self.period}合计最多 {self.count} {self.unit}。"
                "各组共用同一名额。先形成入选清单，再按组统计结果。")

    def comparison(self):
        return ("比较两种筛查时，用同一批候选，各自按规则生成名单。"
                "已有独立真值时可离线比较；需要现场人工确认时，两种方案共用本期名额，"
                "未复核的项目仍为未知。")

    def sampling_example(self):
        if self.count == 1:
            return "可以预先安排跨周期抽查，让部分周期用于高分复核，其他周期用于随机抽查。"
        sample = max(1, self.count // 4)
        return (f"例如{self.period}复核排名靠前的 {self.count - sample} {self.unit}，"
                f"再从其余记录随机抽查 {sample} {self.unit}，共 {self.count} {self.unit}。")

    def missed_cases_example(self):
        return (self.sampling_example()
                + "估计遗漏数时，以抽查确认的异常数除以未入选层实际抽查的数量，再乘以未入选总数。"
                  "分层抽查时逐层估算再相加。汇报每层抽查数量与估计的不确定性，"
                  "没有覆盖的分层无法由这次抽查估计，零命中也不能说明没有遗漏。")


def review_budget(question, history):
    matches = list(BUDGET.finditer("\n".join([*history, question])))
    if not matches:
        return None
    period, count, unit = matches[-1].groups()
    return ReviewBudget(period, int(count), unit)


def budget_is_respected(answer, budget, *, reserve_for_audit=False):
    if not budget:
        return True
    per_group = re.compile(
        rf"(?:每个(?:组|分组|类别|年代)|各组|各年代|每组|per group|per cohort)[^。；\n]{{0,28}}"
        rf"(?:取|复核|选|筛选|给)[^。；\n]{{0,10}}(?:{budget.count}\s*{budget.unit}|(?:前|top)\s*{budget.count}(?!\d))", re.I,
    )
    if any(not re.search(r"不可|不得|不要|避免|禁止|不能", match[0]) for match in per_group.finditer(answer)):
        return False
    if reserve_for_audit and budget.count > 1:
        all_ranked = rf"(?:前|top[ -]?|最高分的)(?:\s*[KＫ]\s*[=＝为:：]\s*|\s*){budget.count}(?!\d)"
        if re.search(all_ranked, answer, re.I):
            return False
    return True
