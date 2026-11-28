"""Реальный mutmut и воспроизводимый отчёт с областью, хешами и статусом каждого изменения."""
import argparse
from collections import Counter
from datetime import datetime,timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
import subprocess


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label",default="latest")
    parser.add_argument("--collect-only",action="store_true")
    args=parser.parse_args()
    if not args.label.replace("-","").isalnum():raise ValueError("Неверное имя отчёта")
    folder=Path("reports");folder.mkdir(exist_ok=True)
    if not args.collect_only:
        with (folder/f"mutation-{args.label}.log").open("w") as log:
            run=subprocess.run(["mutmut","run","--max-children","1"],stdout=log,stderr=subprocess.STDOUT)
        if run.returncode:raise SystemExit(run.returncode)
    mutants={}
    for meta in Path("mutants/app/modules").rglob("*.meta"):
        mutants.update(json.loads(meta.read_text())["exit_code_by_key"])
    if not mutants:raise RuntimeError("Нет результатов mutmut: сначала запустите настоящий прогон")
    statuses={0:"survived",1:"killed",33:"no_tests",None:"not_run"}
    classified={key:statuses.get(value,f"other_exit_{value}") for key,value in mutants.items()}
    sources={str(f):hashlib.sha256(f.read_bytes()).hexdigest() for f in
             [Path("app/modules/orders/service.py"),Path("app/modules/users/service.py")]}
    test_hashes={str(f):hashlib.sha256(f.read_bytes()).hexdigest() for f in Path("tests").rglob("test_*.py")
                 if "integration" not in f.parts and "contracts" not in f.parts}
    report={"checked_at":datetime.now(timezone.utc).isoformat(),"version":importlib.metadata.version("mutmut"),
            "source_hashes":sources,"test_hashes":test_hashes,"total":len(mutants),
            "counts":dict(Counter(classified.values())),"mutants":classified}
    (folder/f"mutation-{args.label}.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in ("mutants","test_hashes")},ensure_ascii=False,indent=2))


if __name__=="__main__":main()
