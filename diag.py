import json,os,poke,urllib.parse
os.makedirs("/tmp/d",exist_ok=True); idx=[]
urls=["https://www.auchan.fr/pokemon-coffret-cartes-pokemon-aventure-a-paldea/pr-C1782973","https://restock-collector.com/pokemon/bundle/30e-anniversaire/"]
mem={}
for i,u in enumerate(urls):
    c=poke.Client(mem)
    try: t=c.get(u); open(f"/tmp/d/{i}.html","w").write(t); idx.append(f"{i} {len(t)} {u}")
    except Exception as e: idx.append(f"{i} {type(e).__name__} {e} {u}")
for k,v in mem.get("robots",{}).items(): open("/tmp/d/robots_"+urllib.parse.urlsplit(k).netloc+".txt","w").write(v["txt"])
open("/tmp/d/index.txt","w").write("\n".join(idx))
