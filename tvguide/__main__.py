import argparse
import json
import os
from pathlib import Path
from .store import replace_source

def main():
    parser = argparse.ArgumentParser(description="TV guide administration")
    sub = parser.add_subparsers(dest="command",required=True)
    imp = sub.add_parser("import",help="Import a permitted canonical JSON dataset")
    imp.add_argument("file")
    imp.add_argument("--database",default=os.getenv("GUIDE_DATABASE","data/guide.sqlite"))
    refresh = sub.add_parser("refresh",help="Refresh configured feeds once")
    refresh.add_argument("--config",default=os.getenv("GUIDE_FEEDS","config/feeds.json"))
    refresh.add_argument("--database",default=os.getenv("GUIDE_DATABASE","data/guide.sqlite"))
    demo = sub.add_parser("demo",help="Create fictional local test listings")
    demo.add_argument("--database",default="work/demo.sqlite")
    serve = sub.add_parser("serve",help="Local development server only")
    serve.add_argument("--port",type=int,default=8080)
    worker = sub.add_parser("worker",help="Scheduled feed refresher")
    args = parser.parse_args()
    public = os.getenv("GUIDE_PUBLIC","true").lower()=="true"
    if args.command=="import":
        dataset=json.loads(Path(args.file).read_text(encoding="utf-8"))
        print("Imported",replace_source(args.database,dataset,public),"programmes")
    elif args.command=="refresh":
        from .feeds import refresh
        print(json.dumps(refresh(args.config,args.database,public)))
    elif args.command=="demo":
        from .demo import dataset
        print("Imported fictional demonstrations:",replace_source(args.database,dataset(),True))
    elif args.command=="serve":
        from .web import create_app
        create_app().run(host="127.0.0.1",port=args.port,debug=False)
    elif args.command=="worker":
        import time
        from .feeds import refresh
        while True:
            pending=False
            try:
                if os.getenv("GUIDE_PERSONAL","false").lower()=="true":
                    from .worker import run_once
                    result=run_once(os.getenv("GUIDE_DATABASE","data/guide.sqlite"),os.getenv("GUIDE_PERSONAL_CACHE","data/personal-cache"))
                    pending=any(r.get("metadata_pending") and not r.get("paused_until") for r in result)
                    if result:print(json.dumps(result),flush=True)
                print(json.dumps(refresh(os.getenv("GUIDE_FEEDS","config/feeds.json"),
                    os.getenv("GUIDE_DATABASE","data/guide.sqlite"),public)),flush=True)
            except Exception as error:
                # Avoid emitting token-bearing URLs or programme payloads into logs.
                print("Feed refresh failed ("+type(error).__name__+"); previous listings retained.",flush=True)
            time.sleep(1 if pending else 30)

if __name__=="__main__":
    main()
