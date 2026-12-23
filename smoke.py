"""Verify a running deployment with real HTTPS and private-session isolation."""
import argparse
import hashlib
import http.cookiejar
import json
import ssl
import urllib.error
import urllib.request
import uuid
from pathlib import Path


def verify(origin,ca_file=None,model=False):
    context=ssl.create_default_context(cafile=ca_file)
    def opener():return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),urllib.request.HTTPSHandler(context=context))
    first,second=opener(),opener()
    def request(client,path,body=None):
        headers={'Content-Type':'application/json','Origin':origin,'X-Same-Symptom':'1','Idempotency-Key':uuid.uuid4().hex}
        req=urllib.request.Request(origin+path,data=None if body is None else json.dumps(body).encode(),headers=headers)
        with client.open(req,timeout=40) as response:return json.load(response),{key.lower():value for key,value in response.headers.items()}
    def start(client):
        with client.open(origin+'/lab',timeout=15) as response:
            if response.status!=200:raise RuntimeError('Landing/lab unavailable')
    start(first)
    pair,_=request(first,'/v1/pairs',{'scenario':'compound'})
    cases=pair['incidents']
    start(second)
    try:request(second,'/v1/incidents/'+cases[0]['id'])
    except urllib.error.HTTPError as error:
        status=error.code;error.close()
        if status!=404:raise RuntimeError('Cross-session access did not fail closed')
    else:raise RuntimeError('Cross-session incident disclosure')
    active,_=request(first,'/v1/export?ids='+cases[0]['id'])
    if active['incidents'][0]['ground_truth'] is not None:raise RuntimeError('Active export leaked ground truth')
    policy='nemotron' if model else 'checklist'
    for case in cases:
        for _ in range(case['budget']):
            result,_=request(first,'/v1/incidents/'+case['id']+'/run',{'policy':policy,'max_steps':1})
            if model and any(e['actor']!='nemotron' or not e['decision'] or e['decision']['source']!='gmi' for e in result['events']):raise RuntimeError('Unexpected controller substitution')
            if result['incident']['status']!='active':break
        if result['incident']['status']!='recovered':raise RuntimeError('Incident did not recover')
    exported,headers=request(first,'/v1/export?ids='+','.join(c['id'] for c in cases))
    if 'attachment' not in headers.get('content-disposition',''):raise RuntimeError('Export attachment header missing')
    if not all(c['ground_truth'] for c in exported['incidents']):raise RuntimeError('Recovered export missing ground truth')
    clone,_=request(first,'/v1/incidents/'+cases[0]['id']+'/replay',{})
    if clone['catalog']!=cases[0]['catalog'] or clone['steps']!=0:raise RuntimeError('Replay configuration mismatch')
    return {'passed':True,'origin':origin,'policy':policy,'tls_verified':origin.startswith('https://'),'cross_session_isolation':True,'recovered':2,'export_verified':True,'replay_verified':True,'model_live_verified':model,'export_sha256':hashlib.sha256(json.dumps(exported,sort_keys=True).encode()).hexdigest()}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin',required=True)
    parser.add_argument('--ca-file')
    parser.add_argument('--model',action='store_true',help='Use real paid model decisions, with no fallback')
    parser.add_argument('--output')
    args=parser.parse_args()
    if not args.origin.startswith(('https://','http://127.0.0.1:')):parser.error('HTTPS origin required outside loopback')
    result=verify(args.origin.rstrip('/'),args.ca_file,args.model)
    data=json.dumps(result,indent=2)
    if args.output:Path(args.output).write_text(data,encoding='utf-8')
    print(data)


if __name__=='__main__':main()
