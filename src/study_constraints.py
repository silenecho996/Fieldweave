"""Constraints that carry across fields in a research-design question."""

from dataclasses import dataclass
from decimal import Decimal
import re


DATA_BOUNDARY = (
    "只把用户明确给出的字段、标签和数据来源当成已知。将缺失或有歧义的条件单独列出，"
    "分别给出目前可做的事和补齐条件后的下一步。观测缺失、未标注、无事件是不同状态。"
    "先判断目标是描述、预测、定位、测量还是因果效应，再检查推荐方法所需的最低条件。"
    "迁移方法时，区分源领域研究结论、可迁移的原理，以及为目标领域提出的待验证方案。"
)

CAUSAL_TARGET = re.compile(
    r"因果|(?:有没有|是否|能否|能不能|会不会|有无)(?:实际|真的|直接)?(?:提高|降低|改善|减少|增加|造成|导致|促进|影响|改变|使|效果)|"
    r"\b(?:causal|causality|treatment effect|impact evaluation|whether .{0,70} (?:improves|reduces|causes))\b", re.I,
)
ASSIGNMENT = re.compile(
    r"自愿|选择偏差|报名|参加者|未参加|随机分配|分配规则|对照组|干预|处理组|实验组|分数线|门槛|"
    r"\b(?:self.select\w*|voluntary|opt.in|random assign\w*|treatment (?:group|status)|control group|intervention|cutoff)\b", re.I,
)
BEFORE_AFTER = re.compile(r"前后|实施前.{0,28}实施后|调整前.{0,28}调整后|\bbefore and after\b", re.I)
AGGREGATE_DATA = re.compile(r"总量|总数|总次数|汇总|整体|(?:每天|每日|每周|每月|逐日|按日).{0,12}(?:人数|次数|流量|客流|销量|销售额|用量|产量|计数)|\baggregate\w*\b", re.I)
CONCURRENT_CHANGE = re.compile(r"同一天|当天.{0,12}(?:开始|也|正好|恰好)|同时.{0,12}(?:开始|变化|实施|调整)|\b(?:simultaneous|same day|at the same time)\b", re.I)
STUDY_DATA = re.compile(r"只有|仅有|我有|我们有|数据|记录|哪些证据|还缺|比较|预测|\b(?:data|records|evidence|prediction|compare)\b", re.I)
SPATIAL_ANNOTATION = re.compile(r"切片|图像|照片|扫描件|画框|边界框|掩膜|轮廓|像素|分割|\b(?:slices?|images?|bounding box|masks?|segmentation)\b", re.I)
RESTRICTED_ANNOTATION = re.compile(r"只(?:有|标|给|记录|知道)|仅(?:有|标|给)|没(?:有)?(?:画框|标注|掩膜|轮廓)|未标注|正例|\b(?:only|unlabelled|unlabeled|positive.only)\b", re.I)
PARTIAL_LABEL_CHANGE = re.compile(
    r"只(?:标(?:了|注了?)?|画(?:了)?|圈(?:了)?)(?:一部分|部分|一些|少量)|"
    r"(?:部分|一部分|少量|其中.{0,5}|只.{0,8})[^，。；？！\n]{0,14}(?:有(?:完整)?轮廓|有标注|被标注)|"
    r"(?:另外|其余|剩下)[^，。；？！\n]{0,13}(?:没标|未标|无标注|没有轮廓)|"
    r"(?:角度|视角|照片|图像|切片)[^，。；？！\n]{0,10}(?:没标|未标|未画|无标注)|"
    r"\b(?:only (?:one|some) (?:view|image|slice)s? (?:is|are) labelled|the other views? (?:are )?unlabelled)\b", re.I,
)
SEGMENTATION = re.compile(r"分割|\bsegmentation\b", re.I)
COARSE_IMAGE_LABELS = re.compile(
    r"(?:只(?:有|给|标|剩)|仅(?:有|给|标))[^。！？\n]{0,14}"
    r"(?:(?:切片|图像|整图|照片|帧)级(?:别)?(?:的)?(?:标签|标注)|"
    r"每张(?:切片|图像|照片)的(?:标签|标注)|哪些(?:切片|图像|照片)(?:可疑|有病灶))|"
    r"\b(?:only have|have only|only) (?:slice|image|frame)[ -]level (?:labels|annotations)\b", re.I,
)
SLICE_INPUT = re.compile(r"切片|\b(?:ct|mri|slices?)\b", re.I)


def coarse_image_label_plan(question, earlier_questions):
    """A screening baseline from coarse labels, with no implied pixel ground truth."""
    if not COARSE_IMAGE_LABELS.search(question):
        return ""
    context = "\n".join([*earlier_questions, question])
    unit = "切片" if SLICE_INPUT.search(context) else "图像"
    grouping = "按患者划分数据，同一患者的切片放在同一集合" if unit == "切片" else "按拍摄对象或场景分组，避免同一对象跨训练集和测试集"
    return (f"**先做{unit}级筛查。** 输入整张{unit}，用已确认的可疑和不可疑标签训练一个二分类基线，"
            f"输出每张{unit}的可疑分数，用于排序和人工复核。如果只标出了可疑样本，其余先保留为未标注，"
            "补核一批阴性样本后再做常规二分类。\n\n"
            f"**怎么验证**　{grouping}。在验证集选筛查阈值，在独立测试集报告可疑样本的召回率和复核量。\n\n"
            "**后续勾轮廓**　现有标签没有像素级边界。做常规监督分割及验证轮廓质量时，需补目标轮廓或掩膜，"
            "并为独立测试对象准备参考标注。")
IMAGE_ACCESS = re.compile(r"只有编号|仅有编号|无原图|没有原图|无法访问原图")
IMAGE_ACCESS_OVERCLAIM = re.compile(
    r"(?:只有编号|仅有编号|无原图|没有原图|无法访问原图)[^。！？\n]{0,26}"
    r"(?:仍可做|此项仍可|也能(?:训练|识别|分类|判断|定位|分割)|仍可(?:训练|识别|分类|判断|定位|分割))"
)
ANNOTATION_TASK = re.compile(r"标注|标签|编号|画框|轮廓|分割|定位|筛查|检测|面积|体积|\b(?:labels?|annotat\w*|bounding box|segment\w*|area|volume)\b", re.I)
ANNOTATION_DECISION = re.compile(r"区分|比较|分别|能(?:做|用|支持|训练|评估|验证|估计)|可疑|正例|标了|没(?:有)?画框|量.{0,8}面积|\b(?:compare|distinguish|what can|area)\b", re.I)
AREA = re.compile(r"面积|\barea\b", re.I)
VOLUME = re.compile(r"体积|\b(?:volume|volumetric)\b", re.I)
CALIBRATED_SLICE = re.compile(r"切片|断层|CT\b|MRI\b|\b(?:tomograph\w*|slice)\b", re.I)
THROUGH_PLANE = re.compile(r"层厚|层间距|切片厚度|切片间距|slice[\s_-]*(?:thickness|spacing)|spacing between slices", re.I)
TRANSFER_REQUEST = re.compile(r"借用|借鉴|借到|借来|借.{0,12}(?:思路|办法|经验)|照搬|移植|跨领域|(?:把|将|沿用)[^。！？\n]{0,55}(?:用于|用到|应用到|迁移|来|放到)|\b(?:adapt|transfer|borrow|repurpose)\b", re.I)
DESIGN_REQUEST = re.compile(r"怎么(?:设计|搭建|做|调整|选择|起步|入手)|如何(?:设计|落地|做|调整|开始)|从哪.{0,8}(?:着手|开始|入手)|初版|做一套|研究方案|验证方案|\b(?:prototype|design|first version|baseline|evaluation plan|where to start)\b", re.I)
PROTOTYPE_REQUEST = re.compile(r"(?:设计|做|搭(?:建)?|落地|试做|试跑)[^。！？\n]{0,18}(?:初版|原型|第一版|试点)|\b(?:design|build|plan)\b[^.?!\n]{0,45}\b(?:prototype|first version|pilot)\b", re.I)
OPERATIONAL_REQUEST = re.compile(
    r"(?:从哪.{0,8}(?:开始|着手|入手)|怎么(?:起步|着手|搭建)|怎么.{0,8}试跑|"
    r"(?:给|写|列|设计|制定)[^。！？\n]{0,28}(?:工作流|流程|方案|步骤|试点|基线|具体方法|起步方法|试跑.{0,6}方法)|"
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
ZERO_EVENTS = re.compile(r"零次|(?:没有|没)(?:记录|识别|检测|看到|听到)|(?:为|等于)\s*[零0]|\bzero (?:events|detections)\b", re.I)
SCREENING = re.compile(r"异常|筛查|告警|排序|\b(?:anomaly|screening|alerts?)\b", re.I)
GROUP_SHIFT = re.compile(r"分(?:组|层|型号)|型号|批次|来源|代际|不同.{0,8}(?:设备|人群|场景|条件)|\b(?:groups?|cohorts?|device types?)\b", re.I)
TWO_GROUPS = re.compile(r"(?:两|二|2)(?:种|类|组|个)|\b(?:two groups|two types)\b", re.I)
SENSOR_LOGS = re.compile(r"传感器|探头|振动|转速|湿度|温度|\b(?:sensors?|vibration|humidity|temperature)\b", re.I)
ALLOCATION_DRAFT = re.compile(
    r"(?:漏检率|未筛中比例)[^。！？\n]{0,30}(?:=|＝|约为|就是|不高|较低|为零|为\s*0|÷)|"
    r"(?:未核验|未复核)(?:记录|样本)?总数[^。！？\n]{0,18}(?:乘|×)|"
    r"(?:乘|×)[^。！？\n]{0,18}(?:未核验|未复核)(?:记录|样本)?总数|"
    r"(?:取前|取|分配|抽查|复核|top\s*)\s*\d+\s*(?:笔|条|个|份|张|页|例|件|项)|"
    r"\d+\s*(?:笔|条|个|份|张|页|例|件|项)[^。！？\n]{0,12}(?:给|分配|随机抽|高分复核)|"
    r"(?:确认异常数|确认阳性数)\s*[/／÷]\s*(?:抽样数|抽查数)", re.I,
)
ZERO_AUDIT = re.compile(r"(?:没有|没|未)(?:发现|查出|抽到)|(?:抽查|抽样)[^。！？\n]{0,18}(?:零命中|0\s*命中|零异常)")
MASK_PIXELS = re.compile(r"(?<![\d.])(\d{1,9})\s*个?\s*像素(?!间距)|像素数\s*(?:是|为|=|：)?\s*(\d{1,9})(?![\d.])")
SPACING_VALUE = r"\s*(?:是|为|=|：)?\s*(\d{1,6}(?:\.\d{1,8})?)\s*(毫米|厘米|mm\b|cm\b)"
ROW_SPACING = re.compile(r"(?:行(?:像素)?间距|垂直(?:方向的?)?(?:像素)?间距)" + SPACING_VALUE, re.I)
COL_SPACING = re.compile(r"(?:列(?:像素)?间距|水平(?:方向的?)?(?:像素)?间距)" + SPACING_VALUE, re.I)


def answer_respects_geometry(question, answer):
    """Keep the perpendicular spacing out of an in-plane measurement."""
    if not (AREA.search(question) and CALIBRATED_SLICE.search(question)):
        return True
    if not VOLUME.search(question):
        # A separate clarification about volume is acceptable. Mentioning thickness in the
        # area calculation as an operand or substitute is not.
        for sentence in re.split(r"[。！？\n]", answer):
            if THROUGH_PLANE.search(sentence) and not re.search(
                    r"(?:仅|只).{0,5}(?:用于|影响|涉及).{0,8}体积|(?:不|无需|不能).{0,8}(?:需|用|参与|代替)|"
                    r"(?:不能|无法|不足以).{0,8}(?:换算|计算|替代|代替)|(?:用于|在计算).{0,6}(?:跨层)?体积", sentence):
                return False
    return not re.search(r"(?:或|或者|or)\s*(?:重建)?\s*(?:层厚|层间距|切片厚度|切片间距|slice thickness|slice spacing)", answer, re.I)


def answer_respects_annotation_inputs(question, answer):
    return not (SPATIAL_ANNOTATION.search(question) and IMAGE_ACCESS_OVERCLAIM.search(answer))


def measured_slice_area(question):
    """Only calculate a value when one unambiguous mask count and both spacings are stated."""
    pixels = {int(first or second) for first, second in MASK_PIXELS.findall(question)}
    if len(pixels) != 1 or VOLUME.search(question):
        return ""
    dimensions = []
    for pattern in (ROW_SPACING, COL_SPACING):
        matches = pattern.findall(question)
        if len(matches) != 1:
            return ""
        value, unit = matches[0]
        value = Decimal(value) * (10 if unit.casefold() in ("厘米", "cm") else 1)
        if value <= 0:
            return ""
        dimensions.append(value)
    count = pixels.pop()
    row, col = dimensions
    area = (count * row * col).normalize()
    output = f"**单层面积为 {area:f} 平方毫米。**\n\n"
    output += f"用掩膜像素数乘行、列像素间距。{count} × {row.normalize():f} × {col.normalize():f} = {area:f}，两个间距均以毫米计。"
    if THROUGH_PLANE.search(question):
        output += "\n\n只有层厚或切片间距时，缺少面内的长度比例，无法换算出平方毫米。"
    return output


def study_focus(question):
    if CAUSAL_TARGET.search(question):
        if (BEFORE_AFTER.search(question) and AGGREGATE_DATA.search(question)
                and not re.search(r"自愿|报名|选择偏差|\b(?:voluntary|opt.in|self.select\w*)\b", question, re.I)):
            return "policy_effect"
        if ASSIGNMENT.search(question) and STUDY_DATA.search(question):
            return "causal"
    asks_for_labels = AREA.search(question) and re.search(r"所需标注|需要.{0,6}标注|什么标注|what labels", question, re.I)
    if (SPATIAL_ANNOTATION.search(question) and ANNOTATION_TASK.search(question) and ANNOTATION_DECISION.search(question)
            and (RESTRICTED_ANNOTATION.search(question) or asks_for_labels)):
        return "annotation"
    if AREA.search(question) and CALIBRATED_SLICE.search(question) and re.search(
            r"换算|怎么.{0,6}(?:算|量)|计算|面积.{0,10}(?:需要|缺少)|\b(?:calculate|measure|convert)\b", question, re.I):
        return "area_measurement"
    if (MEASUREMENT_LIMIT.search(question) and (MEASUREMENT_COMPARISON.search(question) or PROXY_QUESTION.search(question))
            and (EVENT_COUNT.search(question) and COUNT_TARGET.search(question) or PROXY_QUESTION.search(question))):
        return "measurement"
    if (TRANSFER_REQUEST.search(question) and DESIGN_REQUEST.search(question)
            or (PROTOTYPE_REQUEST.search(question) or OPERATIONAL_REQUEST.search(question))
            and OBSERVATION_CONSTRAINT.search(question)):
        return "transfer"
    return ""


PREREQUISITES = {
    "policy_effect": (
        "按两项任务分别写目标、输入和输出。预测看未来观测值，干预评估比较已实施与未实施时的反事实结果。"
        "这是汇总层面的前后观测。用原问题的记录口径讨论可做的描述、干预时点和同期变化，"
        "不要套用个人参加状态、出勤或个人分组。若谈分段回归，说明短序列、周期和同期事件限制归因。"
        "同日开始的两项措施不能从同一个变化点分离。某项提前结束只提供一个额外观察窗口，因果归因仍依赖对照或可解释的识别假设。"
    ),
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
        "只有编号时，只能汇总已有记录或人工标签。要对新图做分类、定位或分割，需要原图或合适的图像特征。"
    ),
    "annotation_revision": (
        "首段回答原方法是否保留，保留前文的对象和标注目标。完整标注的样本可供监督基线，"
        "未标注的样本保留未知状态。按独立对象分组，同一个对象的所有复查或扫描进入同一数据集。"
        "前文已经采用对象级划分时，说明这条继续沿用，只补充如何处理新增的复查。"
        "分割指标只在有可靠目标标注的独立测试样本上计算。缺少标注的部分只做探索性核对。"
        "如果标注只覆盖某个拍摄角度，正式指标只代表该角度。需要评价其他角度时，先在独立对象上补齐参考标注。"
    ),
    "area_measurement": (
        "直接给掩膜换算单层面积的方法，说明所需的两个面内像素间距及单位。"
        "缺少可靠的像素物理间距时，可以报告像素数。仅在用户也问体积时说明相邻切片之间的距离。"
    ),
    "transfer": (
        "指出被迁移的是哪个机制，并写清源任务、目标任务、输入、输出及其差异。"
        "给一个能试跑的起步方式和一个可检验的对照，避免预设需要任意数量的样本。"
        "按独立对象或批次划分，不把未标注对象当负例。目标领域的误报、漏检和效果需要目标场景独立验证。"
    ),
    "grouped_screening": (
        "先说原方法是否保留，以及新增分组差异改变的是特征、评分还是阈值。"
        "先按组核查正常基线，说明如何在独立数据上校准，再与原方案按同一口径比较。保留前文复核总上限。"
        "除确认异常外，人工核对可得到确认正常和无法判定。未知记录保留未知状态。"
    ),
    "measurement": (
        "先把实际记录的变量和研究真正想测的量并排写清。说明现有数据直接支持哪种比较、"
        "什么时候可作为代理，以及如何用额外观测校验这个代理。"
        "问计数时考虑记录覆盖、观测机会、重复与漏记；类别数需要类别标签，独立对象数需要可靠去重或专门的抽样设计。"
        "如果用户问零次识别，解释它只描述记录。只回答题目涉及的量。"
    ),
}


def prerequisite_summary(focus, question):
    """A short data boundary that survives a provider failure and remains visible above generated advice."""
    if focus == "causal":
        return ("预测回答会出现什么结果，因果评估回答参加或接受某项干预改变了多少结果。"
                "先确认是否记录了每个对象的实际参加状态；如果没有，就不能比较参加组和未参加组。")
    if focus == "measurement" and EVENT_COUNT.search(question) and ZERO_EVENTS.search(question):
        return "零次识别表示本次记录没有识别到事件。真实事件是否发生，还受采样覆盖与识别漏检影响。"
    if focus == "annotation":
        text = ("如果只记录了被标为可疑或阳性的对象，未标记对象的状态仍然未知。"
                if RESTRICTED_ANNOTATION.search(question) else "")
        if IMAGE_ACCESS.search(question):
            text += "只有编号时可以汇总已有人工标签。要判断新图像，需要原图或适用的图像特征。"
        if AREA.search(question) and CALIBRATED_SLICE.search(question):
            text += "单层物理面积由掩膜像素数乘两个面内像素间距得到。层厚和层间距用于跨层体积估算。"
        elif AREA.search(question):
            text += "物理面积还需可核对的比例尺或图像标定。拍摄有透视时，先校正后再按比例换算。"
        return text
    return ""


def study_fallback(focus, question, *, prior_method=""):
    if focus == "area_measurement":
        result = ("**单层面积＝掩膜内像素数 × 行像素间距 × 列像素间距。** "
                  "两种间距都以毫米计时，结果是平方毫米。"
                  "掩膜需与影像网格对齐，重采样后使用与掩膜对应的间距。"
                  "缺少可靠的面内物理间距时，先报告掩膜像素数。")
        if VOLUME.search(question):
            result += "估计跨层体积时还要核对图像位置和相邻层的实际距离，再沿切片方向积分。"
        return result
    if focus == "policy_effect":
        return ("| 目标 | 输入 | 输出 |\n| --- | --- | --- |\n"
                "| 预测未来观测值 | 截至预测时点的历史序列和已知日历 | 未来计数的预测值和预测区间 |\n"
                "| 估计措施造成的变化 | 实施时点、前后序列，以及能帮助估计未实施情形的对照或其他证据 | 措施对同一汇总指标的估计影响与不确定性 |\n\n"
                "仅凭一条前后汇总序列，先画出变化并按相同星期或日历条件做描述性比较。"
                "如果时点清楚并且观测量足够，可以探索实施后的水平或趋势变化。"
                "同期事件和原有趋势也可能解释差异。要归因于措施，还需补可比较的未实施单位、"
                "更长序列或同期事件记录，并说明比较所依赖的假设。"
                + ("如果两项措施同日开始，这条序列中的同一变化点无法拆分各自效果。"
                   "其中一项提前结束只能提供额外的比较窗口，仍需核查同期变化。" if CONCURRENT_CHANGE.search(question) else ""))
    if focus == "causal":
        return ("- **现有数据**　能描述结果、变化及变量之间的关联。拿到实际参加记录后，可以用干预前数据"
                "比较两组的结果或变化，但自愿参加造成的未测差异仍可能存在。干预后的出勤不能直接当成干预前控制变量。\n"
                "- **还需的证据**　实际参加或分配记录、可比较的对照组、干预前的混杂变量。若有随机分配，可按分配评估；"
                "只有记录表明某个明确门槛改变了获得干预的机会时，才考虑断点设计。")
    if focus == "annotation_revision":
        method = prior_method or "原分割方法"
        return (f"**保留{method}做监督基线。** 用有完整目标轮廓的样本训练。未标注图像仍是未知，"
                "可以留待补标或作为后续半监督实验的训练材料。\n\n"
                "1. **按独立对象分组**　同一对象的所有角度、复查或切片放在同一集合。"
                "设独立测试集，已用来调参的对象留在开发阶段。\n"
                "2. **先核对标注覆盖**　用有可靠轮廓的独立样本计算 Dice 等分割指标，写明覆盖了哪些对象和视角。"
                "要评价其他角度的正式性能，先给独立测试对象的这些角度补标。")
    if focus == "annotation":
        result = ("- **判断有无**　用图像或切片分类，输出类别或可疑分数。常规二分类需要图像级或切片级的阳性、阴性标签。"
                  "如果只标了可疑图像，先确认未标注状态与阴性标签的区别。\n"
                  "- **标出位置**　用目标检测，输出位置和边界框。常规监督训练与测试需要对应的框标注。\n"
                  "- **勾画轮廓**　用图像分割，输出像素或体素掩膜。先统一边界定义，再准备轮廓或区域掩膜。"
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
    if focus == "grouped_screening":
        return ("**先保留原排序作为对照。** 用开发数据按实际分组重算正常波动范围，"
                "再把各组的读数换成偏离各自基线的程度。样本少的组先用简单的组内偏差规则。\n\n"
                "在同一批独立候选上分别跑原方案和调整方案，记录各组的命中与误报。"
                "人工复核时区分确认正常、确认异常和无法判定。估计漏检还需要从未入选记录中随机抽查。")
    if SCREENING.search(question) and SENSOR_LOGS.search(question):
        return ("**先用滚动中位数偏差做筛查基线。** 对每台设备用此前同工况的记录估计正常水平，"
                "把读数和短窗波动相对于基线的偏差作为分数。停机、检修及缺测先单独标记。"
                "若要比较孤立森林，可把这些偏差作为输入，和单变量偏差排序在同一批数据上比较。\n\n"
                "用较早时段确定评分规则，在独立的后续时段比较复核命中和工作量。"
                "已核实异常可用来检查排序，其他记录先保留未知状态。")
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

    def missed_cases_example(self, *, two_groups=False):
        sampling = self.sampling_example()
        if two_groups and self.count >= 4:
            first_total = self.count // 2
            second_total = self.count - first_total
            audits = max(2, self.count // 4)
            first_audit = audits // 2
            second_audit = audits - first_audit
            sampling = (
                f"如果两组候选数和重要性相近，可以这样试跑。第一组高分复核 {first_total - first_audit} {self.unit}、"
                f"随机抽查 {first_audit} {self.unit}，第二组高分复核 {second_total - second_audit} {self.unit}、"
                f"随机抽查 {second_audit} {self.unit}，共 {self.count} {self.unit}。"
            )
        elif two_groups:
            sampling += "名额过少时，可轮换两组的高分复核和随机抽查。分别记录实际抽样覆盖。"
        return sampling + "\n\n" + missed_cases_guidance()


def missed_cases_guidance():
    return (
        "先冻结入选名单，再从**未入选记录**中随机抽查。高分名单、额外定向复核和随机样本按记录去重，"
        "定向复核结果与随机样本分开统计。\n\n"
        "估计遗漏数时，以抽查确认的异常数除以未入选层实际抽查的数量，再乘以未入选总数。"
        "分层抽查时逐层估算再相加。无法判定的记录单列，优先补核。仍无法判定时，可按全正常和全异常两种假设分别报告估计边界。"
        "未覆盖的分层无法由这次抽查估计。抽查零命中只说明这次未发现，少量样本不足以判断遗漏是否少。\n\n"
        "这个抽查比例描述未入选层的异常比例。只有入选池内的真实异常数也已核实或能可靠估计时，"
        "才可估漏检率＝估计遗漏数 ÷（入选池真实异常数＋估计遗漏数）。样本少时汇报数量和估计的不确定性。"
    )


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
