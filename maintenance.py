"""Consistent SQLite backups and explicit, bounded retention cleanup."""
import argparse
import json
import os
import sqlite3
import time
from pathlib import Path


def backup(database,destination):
    if not Path(database).is_file():raise ValueError('Source database does not exist')
    target=Path(destination)
    target.parent.mkdir(parents=True,exist_ok=True)
    descriptor=os.open(target,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    os.close(descriptor)
    source=sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro',uri=True)
    copy=sqlite3.connect(target)
    try:source.backup(copy)
    finally:copy.close();source.close()


def retention(database,days=7,apply=False):
    if not 1<=days<=3650:raise ValueError('Retention must be 1–3650 days')
    cutoff=time.time()-days*86400
    connection=sqlite3.connect(database)
    try:
        connection.execute('BEGIN IMMEDIATE')
        ids=[row[0] for row in connection.execute('SELECT id FROM incidents WHERE json_extract(state,\'$.created_at\')<?',(cutoff,))]
        if apply:
            for ident in ids:
                for table,column in [('catalog','incident'),('stock','incident'),('orders','incident'),('events','incident'),('requests','incident'),('owners','incident'),('incidents','id')]:
                    connection.execute(f'DELETE FROM {table} WHERE {column}=?',(ident,))
            for table in ('model_usage','actor_model_usage'):connection.execute(f'DELETE FROM {table} WHERE day<date(\'now\',\'-30 days\')')
            connection.commit()
        else:connection.rollback()
        return {'eligible_incidents':len(ids),'applied':apply,'retention_days':days}
    finally:connection.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['backup','prune'])
    parser.add_argument('--db',default='/data/lab.sqlite3')
    parser.add_argument('--destination')
    parser.add_argument('--days',type=int,default=7)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    if args.command=='backup':
        if not args.destination:parser.error('--destination required')
        backup(args.db,args.destination);print('Consistent backup completed')
    else:print(json.dumps(retention(args.db,args.days,args.apply)))


if __name__=='__main__':main()
