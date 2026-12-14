"""Regional references for personal-use guides; no home postcode is inferred."""
import json
import urllib.parse
from pathlib import Path
from .personal import PersonalClient

OUTCODES={"north-east":"NE24","north-west":"M1","yorkshire":"S1","east-yorkshire":"HU1",
 "east-midlands":"NG1","west-midlands":"B1","east":"NR1","london":"SW1A","south-east":"TN1",
 "south":"SO14","south-west":"PL1","west":"BS1","scotland":"EH1","scotland-north":"AB10",
 "scotland-central":"G1","scottish-borders":"TD1","wales":"CF10","northern-ireland":"BT1"}
SKY_BOUQUETS={"north-east":(4101,13),"north-west":(4101,7),"yorkshire":(4101,8),
 "east-yorkshire":(4101,29),"east-midlands":(4101,20),"west-midlands":(4101,3),
 "east":(4101,21),"london":(4101,1),"south-east":(4101,10),"south":(4101,5),
 "south-west":(4101,6),"west":(4101,4),"scotland":(4102,38),"scotland-north":(4102,35),
 "scotland-central":(4102,37),"scottish-borders":(4102,36),"wales":(4104,32),
 "northern-ireland":(4104,33)}
# NE24 reference checked using the published Blyth library postcode, not the owner's address.
INITIAL={"north-east":{"freeview":"64369","freesat":"28835","freely":"64961"}}

def network_for(platform,region,cache):
    if region not in OUTCODES or platform not in {"freeview","freesat","freely"}:
        raise ValueError("Unknown regional guide")
    root=Path(cache);root.mkdir(parents=True,exist_ok=True);path=root/"network-profiles.json"
    try:profiles=json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:profiles=json.loads(json.dumps(INITIAL))
    if profiles.get(region,{}).get(platform):return profiles[region][platform]
    locations=PersonalClient(root/"postcode-reference-cache",100,"https://api.postcodes.io",require_status=False)
    result=locations.get("/postcodes/"+urllib.parse.quote(OUTCODES[region],safe="")+"/autocomplete",{"limit":1},2592000)
    if not result.get("result"):raise ValueError("No reference postcode supplied for region")
    postcode=result["result"][0]
    provider=PersonalClient(root/"network-lookup-cache",100,"https://www."+platform+".co.uk",require_status=False,
        minimum_interval=2,pace_path=root/"everyone-tv-state.json")
    response=provider.get("/api/get-network-id",{"postcode":postcode},2592000)
    network=response.get("data",{}).get("network_id")
    if not network:raise ValueError("Official provider did not resolve the regional reference")
    profiles.setdefault(region,{})[platform]=str(network)
    temp=path.with_suffix(".tmp");temp.write_text(json.dumps(profiles),encoding="utf-8");temp.replace(path)
    return str(network)
