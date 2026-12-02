"""Export the measured comparison and flag fresh/legacy regressions."""
import csv
import json
from pathlib import Path


root=Path(".icm/retrieval-combinations")
archive=Path("docs/experiments/data/retrieval-combinations")


def load(path):
    return json.loads((root/path).read_text())


def table(name, rows):
    columns=list(rows[0])
    with (archive/name).open("w") as stream:
        out=csv.DictWriter(stream,fieldnames=columns,delimiter="\t",lineterminator="\n")
        out.writeheader()
        out.writerows(rows)


def main():
    screen=load("01_screen/metrics.json")
    confirm=load("02_confirm/metrics.json")
    selections=confirm["selection"]
    table("confirmation.tsv", [{"set":group,"policy":policy,**metric}
                                for group,data in selections.items() for policy,metric in data.items()])
    table("pool-at20.tsv", [
        {"set":group,"pool":key,**metric["20"]}
        for pool in (screen["pool"],confirm["pool"])
        for group,data in pool.items()
        for key,metric in data.items()
    ])
    fixed_more=("named","r1","allRequired","essentialFound")
    fixed_less=("negNamed","noise")
    reports=[]
    for candidate in selections["fresh-it"]:
        if candidate=="hook":
            continue
        issues=[]
        for data,groups in ((screen["selection"],("replay","agent","mixed")), (selections,selections)):
            for group in groups:
                baseline=data[group]["hook"]
                metrics=data[group][candidate]
                issues.extend(f"{group}/{k}" for k in fixed_more if metrics[k]<baseline[k])
                issues.extend(f"{group}/{k}" for k in fixed_less if metrics[k]>baseline[k])
        current=selections["fresh-it"][candidate]
        baseline=selections["fresh-it"]["hook"]
        improves_it=current["named"]>baseline["named"] or current["allRequired"]>baseline["allRequired"]
        reports.append({"policy":candidate,"improvesFreshItRecall":improves_it,
                        "issues":issues,"passesQuality":improves_it and not issues})
    (archive/"promotion.json").write_text(json.dumps(reports,indent=2)+"\n")
    print("Quality gate:", [r["policy"] for r in reports if r["passesQuality"]])
    compact={key:screen[key] for key in ("embeddings",)}
    for group in ("replay","agent","mixed","prior-it","prior-en"):
        compact[group]={k:screen["selection"][group][k] for k in selections["fresh-it"]}
    (archive/"screen-finalists.json").write_text(json.dumps(compact,indent=2)+"\n")


if __name__=="__main__":
    main()
