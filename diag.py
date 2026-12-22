import json,os,poke,urllib.parse
os.makedirs("/tmp/d",exist_ok=True); idx=[]
urls=[]
for b in poke.CFG["boutiques"]:
    if b["nom"] in ("Smyths Toys","Micromania","JouéClub","Philibert"): urls+=b["fiches"][:2]
    if b["nom"] in ("Auchan","La Grande Récré","Blazing Tail"): urls.append(b["accueil"])
urls+=["https://nexthobby.fr/","https://nexthobby.fr/?rest_route=/wc/store/v1/products&per_page=20&search=pokemon","https://nexthobby.fr/produit/pokemon-30e-anniversaire-coffret-collection-classeur/","https://www.blazingtail.fr/108990-coffret-poster-pokemon-30eme-anniversaire.html","https://lecrocodeal.com/feed/","https://lecrocodeal.com/coffret-pokemon-dresseur-elite-30e-anniversaire"]
mem={}
for i,u in enumerate(urls):
    c=poke.Client(mem)
    try: t=c.get(u); open(f"/tmp/d/{i}.html","w").write(t); idx.append(f"{i} {len(t)} {u}")
    except Exception as e: idx.append(f"{i} {type(e).__name__} {e} {u}")
for k,v in mem.get("robots",{}).items(): open("/tmp/d/robots_"+urllib.parse.urlsplit(k).netloc+".txt","w").write(v["txt"])
open("/tmp/d/index.txt","w").write("\n".join(idx))
