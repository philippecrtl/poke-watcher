import json,os,poke,urllib.parse
os.makedirs("/tmp/d",exist_ok=True); idx=[]
urls=["https://www.bcd-jeux.fr/511809-pokemon-tcg","https://www.philibertnet.com/fr/212-pokemon","https://www.blazingtail.fr/1323-upc-pokemon","https://restock-collector.com/pokemon/etb/30e-anniversaire/","https://cardz.gg/pokemon/serie/30e-anniversaire","https://www.auchan.fr/recherche?text=pokemon%2030%20ans","https://www.dealabs.com/rss/groupe/pokemon","https://www.dealabs.com/groupe/pokemon","https://news.google.com/rss/search?q=pokemon+30+ans+restock&hl=fr&gl=FR&ceid=FR:fr","https://touteslesbox.fr/feed/","https://maptcg.com/pokemon-30-ans"]
mem={}
for i,u in enumerate(urls):
    c=poke.Client(mem)
    try: t=c.get(u); open(f"/tmp/d/{i}.html","w").write(t); idx.append(f"{i} {len(t)} {u}")
    except Exception as e: idx.append(f"{i} {type(e).__name__} {e} {u}")
for k,v in mem.get("robots",{}).items(): open("/tmp/d/robots_"+urllib.parse.urlsplit(k).netloc+".txt","w").write(v["txt"])
open("/tmp/d/index.txt","w").write("\n".join(idx))
