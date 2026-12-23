"""Run the production ASGI server. Use --dev only for loopback verification."""
import argparse
import logging
import os
import sys
import uvicorn
from production import Settings, create_app


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dev',action='store_true')
    parser.add_argument('--host',default=None)
    parser.add_argument('--port',type=int,default=8080)
    args=parser.parse_args()
    os.umask(0o077)
    if args.dev and args.host not in (None,'127.0.0.1','localhost'):parser.error('Development mode is loopback only')
    try:settings=Settings.environment(args.dev,args.port)
    except (ValueError,OSError) as error:parser.error(str(error))
    logging.basicConfig(level=logging.INFO,format='%(message)s')
    app=create_app(settings)
    uvicorn.run(app,host=args.host or ('127.0.0.1' if args.dev else '0.0.0.0'),port=args.port,workers=1,proxy_headers=not args.dev,forwarded_allow_ips=os.getenv('TRUSTED_PROXY_IP','127.0.0.1'),limit_concurrency=32,backlog=64,timeout_keep_alive=5,timeout_graceful_shutdown=40,server_header=False,access_log=False)


if __name__=='__main__':main()
