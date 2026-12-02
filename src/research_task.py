"""Identify task constraints that change what evidence can answer the question."""

from dataclasses import dataclass
import re


FINANCE = re.compile(r"贷款|信贷|借款|信用风险|违约|逾期|\b(?:loan|credit risk|borrower|default rate)\b", re.I)
AGGREGATE = re.compile(r"汇总|合计|总体|总量|总数|逐月|每月|月度|\b(?:aggregat\w+|monthly|cohort|portfolio)\b", re.I)
FORECAST = re.compile(r"预测|预估|未来|下一季度|下个月|\b(?:forecast\w*|project\w*|next quarter)\b", re.I)
INDIVIDUAL = re.compile(r"个体|个人|单笔|每笔|每位|新借款人|借款人级|\b(?:individual|borrower.level)\b", re.I)
NO_INDIVIDUAL = re.compile(r"(?:没有|缺少|不含|无法获得|拿不到)[^，,。；;？?\n]{0,22}?(?:个人(?:数据|标签|特征)?|个体(?:数据|标签|特征)?|借款人级(?:别数据)?|借款人的特征)|没有每[位个].{0,12}?(?:特征|标签)|\b(?:no|without)\s+(?:individual|borrower.level)\b", re.I)
AGGREGATE_TARGET = re.compile(r"总量|总数|总体|总体率|汇总|(?:月|季度).{0,6}(?:违约数|违约率)|\b(?:total|aggregate|portfolio|rate)\b", re.I)
REPRODUCIBILITY = re.compile(r"开源(?:代码|实现|仓库)|公开(?:代码|数据集)|(?:代码|数据集)公开|可复现(?:的)?数据|\b(?:open.source|public dataset|source code)\b", re.I)
SERIES_EVIDENCE = re.compile(r"时间序列|计数序列|组合违约率预测|ARIMA|SARIMA|\b(?:time.series|aggregate default|portfolio default)\b", re.I)
GRANULARITY_EVIDENCE = re.compile(r"生态谬误|聚合偏差|汇总数据.{0,16}个体|\b(?:ecological (?:fallacy|inference)|aggregation bias|aggregate data.{0,60}individual)\b", re.I)


@dataclass(frozen=True)
class ResearchTask:
    description: str
    search_terms: str
    matching: tuple
    limitation: str

    def supported_by(self, text):
        return all(pattern.search(text) for pattern in self.matching)


def research_task(question):
    if FINANCE.search(question) and AGGREGATE.search(question):
        target = re.sub(NO_INDIVIDUAL, " ", question)
        if NO_INDIVIDUAL.search(question) and INDIVIDUAL.search(target):
            return ResearchTask("从汇总数据判断个人违约风险", "credit risk aggregate data individual inference ecological fallacy",
                                (FINANCE, GRANULARITY_EVIDENCE), "仅提供汇总数据，缺少验证个人层面预测所需的记录")
        if FORECAST.search(question) and AGGREGATE_TARGET.search(target):
            return ResearchTask("预测月度或季度的汇总违约量或违约率", "quarterly aggregate consumer loan default rate time series forecasting",
                                (FINANCE, SERIES_EVIDENCE), "现有个人信用评分资料无法直接回答汇总量预测")
    if REPRODUCIBILITY.search(question):
        return ResearchTask("核对开源实现或公开可复现数据", "open source code public dataset", (REPRODUCIBILITY,),
                            "现有摘要或知识条目没有明确提供所要求的代码或数据证据")
    return None
