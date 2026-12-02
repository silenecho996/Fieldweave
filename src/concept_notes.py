"""Explanatory examples for the three demonstrated concept alignments."""

from collections import defaultdict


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
        "explanation": "定位时，边界框可以标出哪一块需要进一步查看。需要沿边缘勾画形状时，分割掩膜标出哪些像素或体素属于病灶。",
        "rows": IMAGING_ROWS,
        "example": "例如，若想比较两个切片上某一区域的面积，先得到分割掩膜，再按图像像素尺寸换算面积。只需圈出可供进一步查看的位置时，可以用检测框。",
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
        "reason": "异常检测可以在标签稀缺时给出复核线索。有可靠的已确认类别时，可以训练监督分类模型，用历史标签做验证。",
        "rows": (
            ("从标签稀缺的记录里找复核线索", "异常检测", "异常分数或待复核列表", ("FIN-04", "FIN-05")),
            ("利用已有可靠标签判断类别", "有监督分类", "预测类别或分值", ("FIN-02",)),
        ),
        "example": "例如，先取一张模拟交易表，把得分较高的几行交人工复核。有已确认结果的历史记录时，可以用它们评估分类器。",
        "boundary": "异常分数和分类分值用于筛查或研究，认定欺诈仍需独立证据。",
    },
}

PUBLIC_HEALTH_COMPARISON = {
    "heading": "病例数预测和近期传播强度估计对应不同的统计任务",
    "explanation": "病例数预测回答未来可能观察到多少条报告。传播强度估计用时变再生数 Rt 描述传播随时间的变化。",
    "reason": "两者可以用到同一份历史报告序列，但估计对象、时间方向和验证方式不同。前者比较预测和后续观测，后者关注统计量及其不确定性。",
    "rows": (COUNT_FORECAST, TRANSMISSION),
    "example": "例如，同一份按周汇总的数据可以用来讨论下周可能报告多少例，也可以用来回顾近期传播强度如何变化。它们应分别说明假设和不确定性。",
    "boundary": "报告口径变化和延迟会影响解释。两种输出应分别报告。",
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
