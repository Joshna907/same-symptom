"""Fail-closed configuration and optional credentialed provider verification."""
import argparse
import json
import sqlite3
import sys
from pathlib import Path
from production import Settings
from backend import Lab, Nemotron


def check(settings,require_model=False,live=False):
    errors=[]
    if len(settings.secret)<32:errors.append('Session signing secret missing or too short')
    if settings.production and not settings.origin.startswith('https://'):errors.append('Production HTTPS origin missing')
    if require_model and not settings.gmi_key:errors.append('GMI_API_KEY is not configured')
    try:
        lab=Lab(settings.db_path,daily_model_limit=settings.daily_model_limit)
        with lab.db(write=False) as connection:
            if connection.execute('PRAGMA quick_check').fetchone()[0]!='ok':errors.append('Database quick check failed')
    except Exception:errors.append('Database is unavailable')
    result={'ready':not errors,'production':settings.production,'origin':settings.origin,'model_configured':bool(settings.gmi_key),'live_verified':False,'errors':errors}
    if live and not errors:
        if not settings.gmi_key:result['errors'].append('Live verification requires a GMI secret')
        else:
            try:
                case=lab.create()
                lab.reserve_model_attempt(case['id'])
                decision=Nemotron(api_key=settings.gmi_key).choose(lab.evidence(case['id']))
                result.update(live_verified=True,provider_model=decision['returned_model'],provider_latency_ms=decision['latency_ms'])
            except Exception:result['errors'].append('Live provider verification failed; inspect provider configuration without logging the key')
    result['ready']=not result['errors']
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dev',action='store_true')
    parser.add_argument('--require-model',action='store_true')
    parser.add_argument('--live',action='store_true')
    args=parser.parse_args()
    try:result=check(Settings.environment(args.dev),args.require_model,args.live)
    except (ValueError,OSError) as error:result={'ready':False,'live_verified':False,'errors':[str(error)]}
    print(json.dumps(result,indent=2))
    return 0 if result['ready'] else 1


if __name__=='__main__':sys.exit(main())
