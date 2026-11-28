"""Завершить нагрузочный опыт: убрать только ожидающие имитационные задачи своих lab10-load заказов."""
import argparse
import base64
import json
from pathlib import Path
from app.core.config import settings
from app.core.redis import redis_client
from app.database import SessionLocal
from app.models import Order, User


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    if not settings.DEBUG:raise RuntimeError('Разрешено только на локальном DEBUG-стенде')
    with SessionLocal() as db:
        ids=set(row[0] for row in db.query(Order.id).join(User).filter(User.email.like('lab10-load-%@example.com')))
    selected=[]
    for raw in redis_client.lrange('default',0,-1):
        message=json.loads(raw)
        if not message.get('headers',{}).get('task','').startswith('app.tasks.orders.'):
            continue
        body=message.get('body')
        if message.get('properties',{}).get('body_encoding')=='base64':body=base64.b64decode(body)
        positional=json.loads(body)[0]
        if positional and positional[0] in ids:selected.append(raw)
    summary={'queued_total_before':redis_client.llen('default'),'load_tasks_found':len(selected),'removed':0}
    if args.apply and selected:
        # Сначала сохраняем восстанавливаемую копию, затем удаляем только точные совпадения.
        backup=Path('.local/load-queue-backup.json');backup.parent.mkdir(exist_ok=True)
        old=json.loads(backup.read_text()) if backup.exists() else []
        backup.write_text(json.dumps(old+[raw.decode() if isinstance(raw,bytes) else raw for raw in selected]))
        backup.chmod(0o600)
        for raw in selected:summary['removed']+=redis_client.lrem('default',1,raw)
    summary['queued_total_after']=redis_client.llen('default')
    print(json.dumps(summary,ensure_ascii=False))


if __name__=='__main__':main()
