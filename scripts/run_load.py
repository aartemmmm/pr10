"""С компьютера: реальные ступени Locust50/100/200, CSV и временные метки для Grafana."""
import argparse
import csv
import json
from datetime import datetime,timezone
from pathlib import Path
import subprocess
import urllib.request
import urllib.parse

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--users",type=int,nargs="+",default=[50,100,200])
    parser.add_argument("--duration",default="120s")
    parser.add_argument("--spawn-rate",type=int,default=10)
    args=parser.parse_args()
    if not all(1<=n<=2000 for n in args.users):raise ValueError("От1 до2000 клиентов")
    subprocess.run(["docker","compose","exec","-T","api","python","-m","scripts.seed_load",
                    "--users",str(max(args.users))],cwd=ROOT,check=True)
    folder=ROOT/"loadtest/results";folder.mkdir(parents=True,exist_ok=True)
    reports=[]
    for count in args.users:
        stamp=datetime.now(timezone.utc)
        name=f"users-{count}"
        command=["docker","compose","--profile","load","run","--rm","--no-deps","locust",
                 "locust","-f","locustfile.py","--host=http://api:8000","--headless",
                 "--users",str(count),"--spawn-rate",str(args.spawn_rate),"--run-time",args.duration,
                 "--stop-timeout","15","--reset-stats","--only-summary","--csv",f"/app/loadtest/results/{name}",
                 "--csv-full-history","--html",f"/app/loadtest/results/{name}.html"]
        run=subprocess.run(command,cwd=ROOT)
        with (folder/f"{name}_stats.csv").open() as file:
            row=next(row for row in csv.DictReader(file) if row["Name"]=="Aggregated")
        requests=int(row["Request Count"]);failures=int(row["Failure Count"])
        result={"users":count,"spawn_rate":args.spawn_rate,"duration":args.duration,
                "started_at":stamp.isoformat(),"finished_at":datetime.now(timezone.utc).isoformat(),
                "requests":requests,"failures":failures,"error_rate":failures/max(requests,1),
                "rps":float(row["Requests/s"]),"p50_ms":float(row["50%"]),"p95_ms":float(row["95%"]),
                "exit_code":run.returncode}
        metrics={}
        for metric in ("db_pool_checked_out", "db_pool_capacity", "celery_default_queue_length",
                       "rate(process_cpu_seconds_total{job=\"sirius_app\"}[30s])", "process_resident_memory_bytes{job=\"sirius_app\"}"):
            params=urllib.parse.urlencode({"query":metric,"start":stamp.timestamp(),
                    "end":datetime.now(timezone.utc).timestamp(),"step":5})
            with urllib.request.urlopen("http://localhost:9010/api/v1/query_range?"+params,timeout=15) as response:
                metrics[metric]=json.load(response)["data"]["result"]
        (folder/f"{name}-metrics.json").write_text(json.dumps(metrics,ensure_ascii=False,indent=2)+'\n')
        result["metrics"]={}
        for metric,series in metrics.items():
            values=[float(value) for line in series for _,value in line["values"]]
            if values:result["metrics"][metric]={"min":min(values),"max":max(values),
                        "last_by_instance":{line["metric"].get("instance","series"):float(line["values"][-1][1]) for line in series if line["values"]}}
        reports.append(result)
        (folder/"summary.json").write_text(json.dumps(reports,ensure_ascii=False,indent=2)+'\n')
        print(json.dumps(result,ensure_ascii=False),flush=True)


if __name__=="__main__":main()
