"""Production ASGI entry point with private browser sessions and bounded work."""
import contextvars
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import sqlite3
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import anyio
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route
from starlette.exceptions import HTTPException

from backend import Lab, Nemotron, Problem, TOOLS, VERSION
from security import CSP, strict_json

ROOT=Path(__file__).resolve().parent
LOG=logging.getLogger("same_symptom")
CALLER=contextvars.ContextVar("caller",default=None)
ASSETS={"/":"landing.html","/lab":"index.html","/lab/":"index.html","/app.js":"app.js","/style.css":"style.css","/landing.js":"landing.js","/landing.css":"landing.css"}


def secret_value(name):
    filename=os.getenv(name+"_FILE")
    if filename:
        with open(filename,encoding="utf-8") as stream:value=stream.read(8193).strip()
    else:value=os.getenv(name,"").strip()
    if len(value)>8192 or '\n' in value or '\r' in value:raise ValueError(f"Invalid {name} secret format")
    return value


@dataclass
class Settings:
    origin:str
    secret:str
    db_path:str
    production:bool=True
    gmi_key:str=""
    daily_model_limit:int=200
    session_model_limit:int=28
    ip_model_limit:int=56

    @classmethod
    def environment(cls,development=False,port=8080):
        origin=os.getenv("PUBLIC_ORIGIN",f"http://127.0.0.1:{port}" if development else "").rstrip('/')
        parsed=urlsplit(origin)
        if not parsed.hostname or parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password:
            raise ValueError("Set PUBLIC_ORIGIN to the exact site origin, without a path")
        if not re.fullmatch(r"[a-z0-9.-]+",parsed.hostname) or parsed.hostname.endswith('.'):
            raise ValueError("PUBLIC_ORIGIN must use a canonical ASCII hostname")
        if parsed.port is not None and not 1<=parsed.port<=65535:raise ValueError("Invalid origin port")
        origin=parsed.scheme+'://'+parsed.netloc.lower()
        if development:
            if parsed.scheme!='http' or parsed.hostname not in ('127.0.0.1','localhost'):raise ValueError("Development origin must be loopback HTTP")
        elif parsed.scheme!='https':
            raise ValueError("Production requires an HTTPS origin")
        secret=secret_value('SESSION_SECRET') or (secrets.token_urlsafe(48) if development else '')
        if len(secret)<32 or len(set(secret))<8:raise ValueError("SESSION_SECRET must contain at least 32 characters of random secret material")
        def limit(name,default):
            value=int(os.getenv(name,str(default)))
            if not 1<=value<=10000:raise ValueError(f"Invalid {name}")
            return value
        return cls(origin,secret,os.getenv('DATABASE_PATH','.data/hosted.sqlite3'),not development,secret_value('GMI_API_KEY'),limit('DAILY_MODEL_LIMIT',200),limit('SESSION_MODEL_LIMIT',28),limit('IP_MODEL_LIMIT',56))


class HostedLab(Lab):
    def __init__(self,settings):
        super().__init__(settings.db_path,daily_model_limit=settings.daily_model_limit)
        self.settings=settings
        self.model_factory=lambda:Nemotron(api_key=settings.gmi_key)
        with self.db() as c:
            c.executescript("""CREATE TABLE IF NOT EXISTS actor_model_usage(day TEXT, actor TEXT, attempts INTEGER NOT NULL, PRIMARY KEY(day,actor));
            CREATE TABLE IF NOT EXISTS rate_usage(minute INTEGER, actor TEXT, kind TEXT, amount INTEGER NOT NULL, PRIMARY KEY(minute,actor,kind));
            CREATE INDEX IF NOT EXISTS rate_expiry ON rate_usage(minute);""")

    def owned(self,ident,owner):
        if not re.fullmatch('[a-f0-9]{32}',ident):raise Problem('Incident not found',404)
        with self.db(write=False) as c:
            row=c.execute('SELECT owner FROM owners WHERE incident=?',(ident,)).fetchone()
        if not row or not hmac.compare_digest(row[0],owner):raise Problem('Incident not found',404)

    def rate(self,ip_key,write):
        minute=int(time.time()//60)
        kind='write' if write else 'read'
        with self.db() as c:
            c.execute('DELETE FROM rate_usage WHERE minute<?',(minute-1,))
            limits=(('global',120 if write else 600),('ip:'+ip_key,30 if write else 180))
            for actor,maximum in limits:
                row=c.execute('SELECT amount FROM rate_usage WHERE minute=? AND actor=? AND kind=?',(minute,actor,kind)).fetchone()
                if row and row[0]>=maximum:raise Problem('Request rate limit reached. Try again shortly.',429)
            for actor,_ in limits:
                c.execute('INSERT INTO rate_usage VALUES(?,?,?,1) ON CONFLICT(minute,actor,kind) DO UPDATE SET amount=amount+1',(minute,actor,kind))

    def reserve_model_attempt(self,ident):
        caller=CALLER.get()
        if caller:
            owner,ip_key=caller
            day=time.strftime('%Y-%m-%d',time.gmtime())
            with self.db() as c:
                self.check_storage(c)
                limits=(('owner:'+owner,self.settings.session_model_limit),('ip:'+ip_key,self.settings.ip_model_limit))
                for actor,maximum in limits:
                    row=c.execute('SELECT attempts FROM actor_model_usage WHERE day=? AND actor=?',(day,actor)).fetchone()
                    if row and row[0]>=maximum:raise Problem('Your daily model-attempt allowance has been reached. Baselines remain available.',429)
                for actor,_ in limits:
                    c.execute('INSERT INTO actor_model_usage VALUES(?,?,1) ON CONFLICT(day,actor) DO UPDATE SET attempts=attempts+1',(day,actor))
        super().reserve_model_attempt(ident)


def sign_session(owner,expires,secret):
    payload=f'{owner}.{expires}'
    signature=hmac.new(secret.encode(),payload.encode(),hashlib.sha256).hexdigest()
    return payload+'.'+signature


def read_session(token,secret):
    if not token or len(token)>200:return None
    parts=token.split('.')
    if len(parts)!=3 or not re.fullmatch('[a-f0-9]{64}',parts[0]) or not parts[1].isdigit():return None
    try:expires=int(parts[1])
    except ValueError:return None
    if not time.time()<expires<=time.time()+86460:return None
    expected=sign_session(parts[0],expires,secret)
    if not hmac.compare_digest(token.encode(),expected.encode()):return None
    return parts[0]


def create_app(settings):
    lab=HostedLab(settings)
    limiter=anyio.CapacityLimiter(8)
    heavy_slots=anyio.Semaphore(2)
    cookie_name='__Host-ss_session' if settings.production else 'ss_session'
    expected_host=urlsplit(settings.origin).netloc

    async def work(fn,heavy=False):
        if heavy:
            try:heavy_slots.acquire_nowait()
            except anyio.WouldBlock:raise Problem('Controller capacity is busy. Retry the same request shortly.',503)
        try:return await anyio.to_thread.run_sync(fn,limiter=limiter)
        finally:
            if heavy:heavy_slots.release()

    async def dispatch(request):
        ident=uuid.uuid4().hex
        start=time.perf_counter()
        path=request.scope['path']
        owner=None
        new_cookie=None
        try:
            if path=='/healthz':
                def database_ready():
                    with lab.db(write=False) as c:c.execute('SELECT 1').fetchone()
                await work(database_ready)
                response=JSONResponse({'ok':True,'version':VERSION})
            else:
                if len(path)>512 or len(request.scope.get('query_string',b''))>2048:raise Problem('Request target too long',414)
                if request.headers.getlist('host')!=[expected_host]:raise Problem('Untrusted Host header',403)
                origins=request.headers.getlist('origin')
                if len(origins)>1 or (origins and origins[0]!=settings.origin):raise Problem('Cross-origin request rejected',403)
                if settings.production and request.scope['scheme']!='https':raise Problem('HTTPS is required',400)
                ip=request.client.host if request.client else 'unknown'
                ip_key=hmac.new(settings.secret.encode(),ip.encode(),hashlib.sha256).hexdigest()
                await work(lambda:lab.rate(ip_key,request.method=='POST'))
                owner=read_session(request.cookies.get(cookie_name),settings.secret)
                if not owner and request.method in ('GET','HEAD') and (path in ASSETS or path=='/v1/session'):
                    owner=secrets.token_hex(32)
                    new_cookie=sign_session(owner,int(time.time())+86400,settings.secret)
                body={}
                if request.method=='POST':
                    if not owner:raise Problem('Session required. Reload the lab to start a private session.',401)
                    if request.headers.get('sec-fetch-site') in ('same-site','cross-site'):raise Problem('Cross-site mutation rejected',403)
                    if request.headers.get('x-same-symptom')!='1':raise Problem('X-Same-Symptom: 1 header required',403)
                    if request.headers.getlist('content-type')!=['application/json']:raise Problem('Content-Type must be application/json',415)
                    lengths=request.headers.getlist('content-length')
                    if len(lengths)>1 or request.headers.get('transfer-encoding'):raise Problem('Unsupported request framing',400)
                    if lengths:
                        try:length=int(lengths[0])
                        except ValueError:raise Problem('Invalid content length')
                        if not 0<=length<=65536:raise Problem('Body too large',413)
                    data=bytearray()
                    with anyio.fail_after(10):
                        async for chunk in request.stream():
                            data.extend(chunk)
                            if len(data)>65536:raise Problem('Body too large',413)
                    try:body=strict_json(data or b'{}')
                    except (ValueError,UnicodeError,RecursionError):raise Problem('Invalid JSON')
                    if not isinstance(body,dict):raise Problem('JSON object required')
                if request.method in ('GET','HEAD') and path in ASSETS:
                    response=FileResponse(ROOT/'static'/ASSETS[path],headers={'Cache-Control':'no-cache'})
                elif path=='/health' and request.method=='GET':
                    response=JSONResponse({'ok':True,'version':VERSION,'nemotron_configured':bool(settings.gmi_key),'session_auth':True})
                elif path=='/v1/session' and request.method=='GET':
                    response=JSONResponse({'active':True,'expires_in_seconds':86400,'model_configured':bool(settings.gmi_key)})
                else:
                    if not owner:raise Problem('Session required',401)
                    token=CALLER.set((owner,ip_key))
                    try:
                        result=await work(lambda:api_call(request,path,body,owner),heavy=request.method=='POST' and path.endswith('/run'))
                    finally:CALLER.reset(token)
                    if isinstance(result,Response):response=result
                    else:response=JSONResponse(result)
        except Problem as error:response=JSONResponse({'error':str(error),'request_id':ident},status_code=error.status)
        except HTTPException as error:response=JSONResponse({'error':'Request rejected','request_id':ident},status_code=error.status_code)
        except (sqlite3.OperationalError,TimeoutError):response=JSONResponse({'error':'Service is busy. Inspect incident state before retrying.','request_id':ident},status_code=503)
        except Exception:
            LOG.exception('Unhandled request failure; request_id=%s',ident)
            response=JSONResponse({'error':'Internal server error','request_id':ident},status_code=500)
        if new_cookie:
            response.set_cookie(cookie_name,new_cookie,max_age=86400,secure=settings.production,httponly=True,samesite='strict',path='/')
        response.headers.update({'Content-Security-Policy':CSP,'X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','X-Frame-Options':'DENY','Permissions-Policy':'camera=(), microphone=(), geolocation=()','Cross-Origin-Resource-Policy':'same-origin','X-Request-ID':ident})
        if path not in ASSETS:response.headers['Cache-Control']='no-store'
        if settings.production:response.headers['Strict-Transport-Security']='max-age=31536000'
        if response.status_code in (429,503):response.headers['Retry-After']='60' if response.status_code==429 else '2'
        LOG.info(json.dumps({'request_id':ident,'method':request.method,'path':path[:512],'status':response.status_code,'duration_ms':round((time.perf_counter()-start)*1000,2)}))
        return response

    def api_call(request,path,body,owner):
        pieces=path.strip('/').split('/')
        lock=None
        if request.method=='POST' and len(pieces)==4 and pieces[:2]==['v1','incidents']:
            lab.owned(pieces[2],owner)
            lock=lab.session_lock(pieces[2])
            if not lock.acquire(blocking=False):raise Problem('An operation is already running for this incident. Inspect state and retry its original request.',409)
        try:return route_api(request,path,body,owner)
        finally:
            if lock:lock.release()

    def route_api(request,path,body,owner):
        method=request.method
        if path=='/v1/actions' and method=='GET':return TOOLS
        if path=='/v1/export' and method=='GET':
            if set(request.query_params)!={'ids'} or len(request.query_params.getlist('ids'))!=1:raise Problem('Supply incident ids only')
            ids=request.query_params['ids'].split(',')
            if not 1<=len(ids)<=2 or len(set(ids))!=len(ids):raise Problem('Export one or two distinct incidents')
            for value in ids:lab.owned(value,owner)
            payload=lab.export(ids)
            return JSONResponse(payload,headers={'Content-Disposition':'attachment; filename="same-symptom-replay.json"'})
        if path=='/v1/incidents' and method=='POST':
            fields(body,{'seed','scenario','budget'})
            return lab.create(body.get('seed'),body.get('scenario','single'),body.get('budget',14),owner=owner)
        if path=='/v1/pairs' and method=='POST':
            fields(body,{'scenario'})
            return lab.create_pair(body.get('scenario','single'),owner=owner)
        pieces=path.strip('/').split('/')
        if len(pieces) in (3,4) and pieces[:2]==['v1','incidents']:
            incident=pieces[2]
            lab.owned(incident,owner)
            if len(pieces)==3 and method=='GET':return lab.view(incident)
            if len(pieces)==4:
                action=pieces[3]
                if method=='GET' and action=='events':return lab.events(incident)
                if method=='GET' and action=='reveal':return lab.reveal(incident)
                if method=='POST':
                    if action=='actions':
                        fields(body,{'action'})
                        return lab.act(incident,body.get('action'),request.headers.get('idempotency-key'))
                    if action=='checkout':
                        fields(body,set())
                        return lab.act(incident,'purchase',request.headers.get('idempotency-key'))
                    if action=='replay':
                        fields(body,set())
                        return lab.replay(incident,owner=owner)
                    if action=='run':
                        fields(body,{'policy','max_steps'})
                        steps=body.get('max_steps',1)
                        if steps!=1 or type(steps)is not int:raise Problem('Hosted requests execute exactly one controller step')
                        return lab.run_request(incident,body.get('policy','nemotron'),1,request.headers.get('idempotency-key'))
        raise Problem('Route not found',404)

    def fields(body,allowed):
        if set(body)-allowed:raise Problem('Unknown request fields')

    app=Starlette(debug=False,routes=[Route('/{path:path}',dispatch,methods=['GET','POST'])],max_body_size=65536)
    app.state.lab=lab
    app.state.settings=settings
    return app
