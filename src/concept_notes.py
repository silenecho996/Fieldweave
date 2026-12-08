"""Explanatory examples for the three demonstrated concept alignments."""

from collections import defaultdict
import re


IMAGING_ROWS = (
    ("勾画目标的精确轮廓", "图像分割", "逐像素或逐体素的区域掩膜", ("MED-04", "MED-06", "MED-07")),
    ("标出目标的大致位置", "目标检测", "位置和边界框", ("MED-09",)),
    ("给整张图或已选区域分配类别", "图像分类", "类别或概率（一般术语说明）", ()),
)
COUNT_FORECAST = ("预测未来报告病例数", "时间序列预测", "未来计数与预测区间", ("EPI-03", "EPI-04"))
TRANSMISSION = ("描述近期传播强度的变化", "估计时变再生数 Rt", "随时间变化的 Rt 及其不确定性", ("EPI-07",))


DETAILS = {
    "图像分割": {
        "heading": "标大致位置用目标检测，勾画轮廓用图像分割",
        "explanation": "如果「病灶区域识别」指勾画病灶的边界，对应图像分割。只标出大致位置是目标检测。只判断整张图上是否有病灶是图像分类。",
        "rows": IMAGING_ROWS,
        "example": "例如，要测一张 CT 切片上的病灶面积，可以数掩膜内的像素，再乘以该切片的行像素间距和列像素间距。两种间距均以毫米计时，结果为平方毫米。",
        "boundary": "这是研究需求到计算任务的对应关系。开始前仍需定义目标区域和标注标准。",
    },
    "目标检测": {
        "heading": "只需标出大致位置，对应目标检测",
        "explanation": "影像中的病灶定位是研究需求。用目标检测表达时，输出通常是矩形边界框，可指出所在位置和大致范围。",
        "reason": "框能帮助定位，却无法提供逐像素的边界。研究需要精确形状或面积时，对应图像分割。",
        "rows": (IMAGING_ROWS[1], IMAGING_ROWS[0], IMAGING_ROWS[2]),
        "example": "例如，在一批切片中圈出需要进一步审阅的区域，框通常就能表达位置。要量出区域面积，还要有轮廓。",
        "boundary": "检测任务输出的是定位线索，框的标注范围也会影响训练和评估。",
    },
    "异常检测": {
        "heading": "缺少已确认标签时，交易筛查可对应异常检测",
        "explanation": "筛查可疑交易是人工复核之前的研究需求。异常检测按交易特征与常见模式的差异打分，可把需要优先查看的记录排在前面。",
        "reason": "缺少可靠标签时，可按异常程度给交易排序。有足够且可靠的正常和欺诈标签时，可训练监督分类模型，再用独立的已核验记录评估。",
        "rows": (
            ("从标签稀缺的记录里找复核线索", "异常检测", "异常分数或待复核列表", ("FIN-04", "FIN-05")),
            ("利用已有可靠标签判断类别", "有监督分类", "预测类别或分值", ("FIN-02",)),
        ),
        "example": "例如，每批只能复核 20 笔时，可按异常分数排序后复核前 20 笔。如果还想了解遗漏，可改为复核前 16 笔，再从其余交易随机抽查 4 笔。抽查结果只能用于估计遗漏，抽到的样本少时要说明不确定性。",
        "boundary": "异常分数和分类分值用于筛查或研究，认定欺诈仍需独立证据。",
    },
}

PUBLIC_HEALTH_COMPARISON = {
    "heading": "病例数预测看未来病例数，Rt 估计看近期传播强度",
    "explanation": "前者预测未来会报告多少新增病例，并用之后公布的病例数验证。后者估计时变再生数 Rt，用来判断当前条件下传播是趋于扩大还是收缩，并报告估计的不确定性。",
    "rows": (COUNT_FORECAST, TRANSMISSION),
    "example": "例如，「预计下周报告 100 例」是病例数预测，「估计上周的 Rt 高于 1」是对传播强度的判断。这两个结论各有自己的不确定性。",
    "boundary": "估计 Rt 还需要合适的传播间隔分布，并应检查病例的时间口径和报告延迟。如果只有按周汇总的数据，要选能处理周度数据的方法，避免直接当成每日数据。",
}


def slice_screening_detail(question, available_ids):
    if not (re.search(r"(?:哪[些几张]|哪些).{0,9}切片.{0,14}(?:值得|需要|优先|可疑|复核|再看)", question)
            and re.search(r"轮廓|边缘|边界", question) and re.search(r"分别|和|以及|区别", question)
            and not re.search(r"定位|画框|大致位置|面积|体积", question)):
        return None
    return {
        "heading": "筛选切片用分类，勾画边缘用分割",
        "explanation": "判断哪张切片值得复核，是切片级分类或排序。描出同一张切片上可疑区域的边缘，是图像分割。",
        "rows": [
            {"goal": "找出值得复核的切片", "task": "切片级分类或排序", "output": "每张切片的类别或可疑分数", "entry_ids": []},
            {"goal": "勾画可疑区域的边缘", "task": "图像分割", "output": "像素级掩膜或轮廓",
             "entry_ids": [entry_id for entry_id in IMAGING_ROWS[0][3] if entry_id in available_ids]},
        ],
        "boundary": "一张切片的标签可以说明它是否可疑。要监督模型勾画边缘，还需要轮廓或掩膜标注。",
    }


def alignment_detail(results, available_ids, *, focused=False):
    if not results:
        return None
    lead = results[0]
    targets = {item["target"] for item in results}
    detail = None if focused else DETAILS.get(lead["target"])
    if not focused and {COUNT_FORECAST[1], TRANSMISSION[1]} <= targets:
        detail = PUBLIC_HEALTH_COMPARISON
    if detail is None:
        rows = [{"goal": item["source"], "task": item["target"], "output": item["explanation"],
                 "entry_ids": [entry_id for entry_id in item["entry_ids"] if entry_id in available_ids]}
                for item in results[:3]] if not focused and len(results) > 1 else []
        return {"heading": f"{lead['source']}，对应{lead['target']}",
                "explanation": lead["explanation"], "rows": rows}
    response = {**detail, "rows": []}
    for goal, task, output, entry_ids in detail["rows"]:
        ids = [entry_id for entry_id in entry_ids if entry_id in available_ids]
        if not entry_ids or ids:
            response["rows"].append({"goal": goal, "task": task, "output": output, "entry_ids": ids})
    return response


def concept_evidence_passages(detail, lead):
    """Give the reviewer the same source-linked teaching material as the model."""
    if not detail:
        return {}
    passages = defaultdict(list)
    for entry_id in lead["entry_ids"]:
        passages[entry_id].append(lead["explanation"])
    for row in detail["rows"]:
        for entry_id in row["entry_ids"]:
            passages[entry_id].append("。".join(row[key] for key in ("goal", "task", "output")))
    return passages
