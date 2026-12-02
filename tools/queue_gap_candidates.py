"""Import four source-checked research examples into the existing review queue."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from literature import LiteratureStore, article_record
from workspace_store import WorkspaceStore


EXAMPLES = (
    {
        "case": "MED", "doi": "10.1378/chest.14-2608", "year": 2015, "venue": "Chest",
        "title": "Lung Ultrasound-Implemented Diagnosis of Acute Decompensated Heart Failure in the ED: A SIMEU Multicenter Study",
        "authors": (("Emanuele", "Pivetta"), ("Alberto", "Goffi")),
        "url": "https://pubmed.ncbi.nlm.nih.gov/25654562/",
        "concept": "床旁超声的诊断方法学",
        "scenario": "比较急诊研究中加入床旁肺超声前后的判别表现",
        "method": "前瞻性多中心诊断准确性研究",
        "rationale": "研究比较初始评估和加入超声后的评估，与独立病历判定对照。",
        "conditions": "需要预先定义纳入标准、参考判定及阅片盲法等评价流程。原研究对象为急诊成人。",
        "limitations": "针对特定人群与研究设置，不能据此推断其他场景的表现或替代临床判断。",
    },
    {
        "case": "EPI", "doi": "10.15585/mmwr.mm6706a2", "year": 2018, "venue": "MMWR",
        "title": "Interim Estimates of 2017–18 Seasonal Influenza Vaccine Effectiveness — United States, February 2018",
        "authors": (("Brendan", "Flannery"), ("Jessie R.", "Chung"), ("Edward A.", "Belongia")),
        "url": "https://www.cdc.gov/mmwr/volumes/67/wr/mm6706a2.htm",
        "concept": "疫苗效果与年龄分层",
        "scenario": "回顾公开门诊观测研究如何报告各年龄段的估计及不确定性",
        "method": "检测阴性设计与年龄分层估计",
        "rationale": "原研究比较门诊受试者的接种状态，并报告按年龄分层的调整估计与置信区间。",
        "conditions": "记录接种状态、年龄和检验结果，并报告分析时间与调整变量。",
        "limitations": "属于特定流感季和门诊结局的中期观察研究，不能直接外推至其他季节或重症结局。",
    },
    {
        "case": "FIN", "doi": "10.1111/jofi.13090", "year": 2022, "venue": "The Journal of Finance",
        "title": "Predictably Unequal? The Effects of Machine Learning on Credit Markets",
        "authors": (("Andreas", "Fuster"), ("Paul", "Goldsmith-Pinkham"), ("Tarun", "Ramadorai"), ("Ansgar", "Walther")),
        "url": "https://onlinelibrary.wiley.com/doi/10.1111/jofi.13090",
        "concept": "信用模型的公平性与偏差审计",
        "scenario": "比较信用模型在不同群体中的表现和可能的分布影响",
        "method": "分群比较与模型分布影响分析",
        "rationale": "原研究使用美国住房抵押贷款数据比较传统模型和机器学习，并分析不同借款群体的影响。",
        "conditions": "需要定义群体、数据范围、对照模型和审计指标，并依法管理敏感属性。",
        "limitations": "结论依赖数据、模型和场景，不能据此认定法律合规或普遍适用的算法优劣。",
    },
    {
        "case": "FIN", "doi": "10.1093/rfs/hhy090", "year": 2019, "venue": "The Review of Financial Studies",
        "title": "How Do Payday Loans Affect Borrowers? Evidence from the U.K. Market",
        "authors": (("John", "Gathergood"), ("Benedict", "Guttman-Kenney"), ("Stefan", "Hunt")),
        "url": "https://academic.oup.com/rfs/article/32/2/496/5071904",
        "concept": "信贷政策评估与因果推断",
        "scenario": "利用审批分数阈值附近的贷款审批差异评估借款结果",
        "method": "模糊断点回归",
        "rationale": "原研究使用审批分数附近的贷出概率变化估计阈值附近借款人获得贷款的局部影响。",
        "conditions": "需要记录分数和阈值、审批与结果，并检查阈值两边可比性及分数操纵。",
        "limitations": "识别的是特定市场、时期及阈值附近的局部效应，不能外推到所有借款人或其他规则。",
    },
)


def queue_examples(workspace):
    catalog = LiteratureStore(workspace)
    prior = {(row["article_id"], row["case_code"], row["method"]) for row in workspace.candidates()}
    created = []
    for example in EXAMPLES:
        case_code, doi = example["case"], example["doi"]
        with workspace.connect(write=True) as conn:
            existing = conn.execute(
                "SELECT id FROM literature_articles WHERE lower(json_extract(data, '$.doi'))=? LIMIT 1",
                (doi.lower(),),
            ).fetchone()
            if existing:
                article_id = existing["id"]
                conn.execute("INSERT OR IGNORE INTO literature_cases (case_code, article_id, kind) VALUES (?, ?, 'article')",
                             (case_code, article_id))
            else:
                raw = {"DOI": doi, "title": [example["title"]], "container-title": [example["venue"]],
                       "issued": {"date-parts": [[example["year"]]]},
                       "author": [{"given": given, "family": family} for given, family in example["authors"]],
                       "curation": "Bibliography checked against the primary record", "source_url": example["url"]}
                article = article_record("Crossref", raw)
                catalog._store_article(conn, case_code, "article", "Crossref", article, raw)
                article_id = article["id"]
        if (article_id, case_code, example["method"]) in prior:
            continue
        created.append(workspace.candidate({
            "article_id": article_id, "case_code": case_code,
            **{field: example[field] for field in ("title", "scenario", "concept", "method", "rationale", "conditions", "limitations")},
            "evidence": f"{example['title']} ({example['year']})\n{example['url']}\nhttps://doi.org/{doi}",
            "notes": "根据原始论文摘要或研究方法整理的待核对条目。审核时应核对全文出处、适用条件和局限。",
        }))
    return created


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    args = parser.parse_args()
    drafts = queue_examples(WorkspaceStore(args.workspace.resolve()))
    print(f"待核对条目新增 {len(drafts)} 条")
    for draft in drafts:
        print(draft["case_code"], draft["status"], draft["method"])


if __name__ == "__main__":
    main()
