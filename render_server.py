"""Render-only entry point; Render terminates TLS and redirects HTTP to HTTPS."""
import logging
import os
from urllib.parse import urlsplit

import uvicorn
from production import Settings, create_app


class RenderEdge:
    def __init__(self,app):self.app=app
    async def __call__(self,scope,receive,send):
        if scope['type']=='http':
            # Only Render's managed web-service ingress can reach this entry point.
            # Ignore visitor-supplied forwarded headers, including spoofed client IPs.
            scope=dict(scope,scheme='https')
        await self.app(scope,receive,send)


def configuration():
    if os.getenv('RENDER')!='true':raise ValueError('This entry point requires the Render platform')
    origin=os.environ.get('RENDER_EXTERNAL_URL','').rstrip('/')
    host=urlsplit(origin).hostname or ''
    if not host.endswith('.onrender.com') or urlsplit(origin).scheme!='https':
        raise ValueError('Render must provide its HTTPS onrender.com service URL')
    if os.getenv('PUBLIC_ORIGIN') not in (None,'',origin):raise ValueError('PUBLIC_ORIGIN must match the Render service URL')
    os.environ['PUBLIC_ORIGIN']=origin
    os.environ.setdefault('DATABASE_PATH','/tmp/same-symptom/lab.sqlite3')
    return Settings.environment()


def main():
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO,format='%(message)s')
    settings=configuration()
    uvicorn.run(RenderEdge(create_app(settings)),host='0.0.0.0',port=int(os.getenv('PORT','10000')),
                workers=1,proxy_headers=False,limit_concurrency=32,backlog=64,
                timeout_keep_alive=5,timeout_graceful_shutdown=40,server_header=False,access_log=False)


if __name__=='__main__':main()
