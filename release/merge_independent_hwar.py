"""Join the existing historical public dataset to the author's provisional 2026 estimates.
Keep Retrosheet identities stable.  No raw third-party metric export, no live scraping.
The original research remains coverage-limited and source-reuse review is outstanding.
"""
import csv, json, math, unicodedata, urllib.request, zipfile, io
from pathlib import Path
from collections import Counter, defaultdict

ROOT=Path(__file__).resolve().parents[1]
DIR=ROOT/"release"/"independent_hwar"
PLAYER=ROOT/"data"/"hwar_preview"
REGISTER="836c6e8ad3904d175a6efa858eccc54a59bb8b53"
REG_URL=f"https://github.com/chadwickbureau/register/archive/{REGISTER}.zip"
TRACKER="https://www.mlb.com/news/mlb-2026-2027-free-agents-trades-offseason-transaction-tracker"
TEAMS=set("ARI ATL BAL BOS CHC CHW CIN CLE COL DET HOU KCR LAA LAD MIA MIL MIN NYM NYY ATH PHI PIT SDP SEA SFG STL TBR TEX TOR WSH".split())
TEAM_MAP={"KC":"KCR","SD":"SDP","SF":"SFG","TB":"TBR","OAK":"ATH","CWS":"CHW","AZ":"ARI","WSN":"WSH"}
def read(path):
    with path.open(encoding="utf-8",newline="") as f:return list(csv.DictReader(f))
def write(path,rows):
    fields=list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
def num(x):return float(x) if x not in ("",None,"NA") else 0.
def norm(s):
    return "".join(x for x in unicodedata.normalize("NFKD",s.lower()) if x.isascii() and x.isalnum()).removesuffix("jr")
def team(s):
    return ";".join(TEAM_MAP.get(t,t) for t in s.split(";") if t)
def register(ids):
    # Open Data Commons Attribution: Chadwick Baseball Bureau Persons Register.
    # Pin the version and use only the MLBAM-to-Retrosheet crosswalk.
    request=urllib.request.Request(REG_URL,headers={"User-Agent":"hWAR-research-release"})
    with urllib.request.urlopen(request,timeout=120) as f:raw=f.read()
    mapping={}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for name in z.namelist():
            if "/data/people-" not in name or not name.endswith(".csv"):continue
            for r in csv.DictReader(io.TextIOWrapper(z.open(name),encoding="utf-8-sig")):
                mid=r.get("key_mlbam","").strip();rid=r.get("key_retro","").strip()
                if mid in ids and rid:
                    if mid in mapping and mapping[mid]!=rid:raise ValueError("Ambiguous MLBAM mapping "+mid)
                    mapping[mid]=rid
    return mapping
def merge():
    history=[r for r in read(PLAYER/"players.csv") if int(r["Season"])<=2025]
    current=[r for r in read(DIR/"estimates.csv") if r["Season"]=="2026"]
    forecasts=read(DIR/"trajectory_forecasts.csv")
    assert len(history)==15521 and len(current)==1472 and len(forecasts)==1473
    ids={r["ID"] for r in current+forecasts}
    cross=register(ids)
    historical_ids={r["ID"] for r in history}
    latest={r["ID"]:r for r in sorted(history,key=lambda r:int(r["Season"]))}
    # Stable cross-provider IDs. New players use their Retrosheet key when present.
    # Do not merge by name when the identity is not known.
    mapped={i:cross.get(i,"mlbam:"+i) for i in ids}
    assert len(set(mapped.values()))==len(mapped)
    matched=sum(v in historical_ids for v in mapped.values())
    assert matched>=1100,("Unexpected ID overlap",matched)
    for r in current+forecasts:
        raw=r["ID"];r["MLBAM_ID"]=raw;r["ID"]=mapped[raw]
        r["Teams"]=team(r["Teams"])
        r["OPS"]="";r["ERA"]="" # no source rate-stat export in this release
        r["Model_Version"]="Independent coverage-limited hWAR*"
        r["Affiliation_Status"]="2026 season affiliation" if r["Season"]=="2026" else "Provisional offseason affiliation"
        assert all(math.isfinite(float(r[k])) for k in ("Age","PA","IP","hWAR","Hitting_hWAR","Pitching_hWAR"))
        assert abs(num(r["hWAR"])-num(r["Hitting_hWAR"])-num(r["Pitching_hWAR"]))<.00001
    # Minimal factual counting totals from the saved Nov 25 research snapshot.
    # Retain missing values and compute rates from counts, not provider metrics.
    counts=read(DIR/"counting_2026.csv")
    byid={r["ID"]:r for r in counts}
    assert len(counts)==len(byid)==1472
    assert set(byid)=={r["MLBAM_ID"] for r in current}
    def ratio(n,d):return str(n/d) if d>0 else ""
    for r in current:
        v=byid[r["MLBAM_ID"]]
        for k,x in v.items():
            if k!="ID":
                assert not x or (int(x)>=0 and int(x)==float(x))
                r[k]=x
        if v["b_pa"]:
            assert abs(num(r["PA"])-num(v["b_pa"]))<.001
            ab,h,bb,hbp,sf=[num(v[k]) for k in ("b_ab","b_h","b_w","b_hbp","b_sf")]
            assert h<=ab
            tb=h+num(v["b_d"])+2*num(v["b_t"])+3*num(v["b_hr"])
            r["AVG"]=ratio(h,ab);r["OBP"]=ratio(h+bb+hbp,ab+bb+hbp+sf)
            r["SLG"]=ratio(tb,ab)
            r["OPS"]=str(float(r["OBP"])+float(r["SLG"])) if r["OBP"] and r["SLG"] else ""
            r["ISO"]=str(float(r["SLG"])-float(r["AVG"])) if r["SLG"] and r["AVG"] else ""
            r["BB_rate"]=ratio(bb,num(v["b_pa"]));r["K_rate"]=ratio(num(v["b_k"]),num(v["b_pa"]))
            r["BABIP"]=ratio(h-num(v["b_hr"]),ab-num(v["b_k"])-num(v["b_hr"])+sf)
        if v["p_ipouts"]:
            outs=num(v["p_ipouts"])
            assert abs(num(r["IP"])*3-outs)<.001
            r["ERA"]=ratio(27*num(v["p_er"]),outs)
            r["WHIP"]=ratio(3*(num(v["p_h"])+num(v["p_w"])),outs)
            r["RA9"]=ratio(27*num(v["p_r"]),outs)
            r["K_minus_BB_rate"]=ratio(num(v["p_k"])-num(v["p_w"]),num(v["p_bfp"]))
        r["Counting_Stats_Source"]="Saved Nov 25 2026 season research snapshot; basic factual totals only, rates independently calculated; not independently rechecked against official final totals"
    print("2026 counting stats:",len(counts),"player IDs;",sum(bool(v["b_pa"]) for v in counts),"batting;",sum(bool(v["p_ipouts"]) for v in counts),"pitching")
    # Verified missed season: Westburg did not appear in MLB in 2026.
    w=next(r for r in forecasts if r["MLBAM_ID"]=="676059")
    current.append(dict(Season="2026",ID=w["ID"],MLBAM_ID="676059",Player=w["Player"],Teams="BAL",Position=w["Position"],Age=str(num(w["Age"])-1),PA="0",IP="0",Hitting_hWAR="0",Pitching_hWAR="0",hWAR="0",OPS="",ERA="",Status="No MLB appearances; season-ending elbow surgery",Defense_Coverage="Not applicable; no appearances",Park_Coverage="Not applicable",Affiliation_Status="Baltimore; reported missed season",Model_Version="Verified absence, not talent estimate"))
    # Recovery scenario based on observed pre-injury workload; avoid counting a
    # confirmed missed year as a second, independent reduction in ability.
    # The factor is an illustrative availability assumption, not a medical prediction.
    w["PA"]=str(.75*num(w["Healthy_PA"]));w["Hitting_hWAR"]=str(num(w["Talent_PA"])*num(w["PA"])/600)
    w["hWAR"]=str(num(w["Hitting_hWAR"])+num(w["Pitching_hWAR"]))
    w["Status"]="2027 return-to-play scenario*; 75% of recent healthy workload; reported on track for Opening Day"
    w["Availability_Source"]="https://www.mlb.com/news/jordan-westburg-season-ending-right-elbow-surgery ; https://www.cbssports.com/fantasy/baseball/news/orioles-jordan-westburg-on-track-for-opening-day/"
    # Reconcile against the full reviewed signing and trade ledgers, without
    # treating minor-league deals as guaranteed MLB roster positions.
    bundle=json.loads((ROOT/"site"/"app.json").read_text())
    sign=list(csv.DictReader(io.StringIO(next(f["content"] for f in bundle if f["name"]=="data/free_agency_tracker.csv"))))
    trades=list(csv.DictReader(io.StringIO(next(f["content"] for f in bundle if f["name"]=="data/trade_history.csv"))))
    extra=read(DIR/"reported_moves.csv")
    byname=defaultdict(list)
    for r in forecasts:byname[norm(r["Player"])].append(r)
    # Use latest dated transactions, preserve historical team record.
    events=[]
    for r in sign:
        if r["Status"].lower() in ("official signing","reported agreement","re-signed","accepted qualifying offer","waiver claim"):
            events.append((r["Reported_Date"],r["Player"],r["New_Team_ID"],r["Status"],r["Source_URL"]))
    for r in trades:
        if r["Status"].lower() in ("official trade","reported trade"):
            events.append((r["Transaction_Date"],r["Player"],r["To_Team_ID"],r["Status"],r["Source_URL"]))
    for r in extra:
        if r["Status"]!="Minor league deal":events.append((r["Date"],r["Player"],r["To"],r["Status"],r["Source"]))
    moved=0
    for date,name,club,status,source in sorted(events,key=lambda x:x[0]):
        found=byname.get(norm(name),[])
        if len(found)==1 and club in TEAMS:
            r=found[0]
            r["Teams"]=club;r["Affiliation_Status"]=status+" (reported; roster slot not guaranteed)"
            r["Affiliation_Source"]=source;r["Affiliation_Date"]=date;moved+=1
    # Incorporate reviewed additions in the actual tracker; minor-league
    # agreements and waiver claims are identified separately, not salary events.
    def pack(name,rows):
        entry=next(f for f in bundle if f["name"]==name)
        fields=list(csv.DictReader(io.StringIO(entry["content"])).fieldnames)
        stream=io.StringIO()
        writer=csv.DictWriter(stream,fieldnames=fields,extrasaction="ignore")
        writer.writeheader();writer.writerows(rows);entry["content"]=stream.getvalue()
    sk={(norm(r["Player"]),r["New_Team_ID"]) for r in sign}
    tk={(norm(r["Player"]),r["From_Team_ID"],r["To_Team_ID"]) for r in trades}
    added_s=added_t=0
    for e in extra:
        name=e["Player"];date=e["Date"];frm=e["From"];to=e["To"];status=e["Status"]
        key=norm(name)
        if status=="Official trade":
            if (key,frm,to) in tk:continue
            pair="-".join(sorted([frm.lower(),to.lower()]))
            deal="2026-12-01-"+pair
            trades.append(dict(Trade_ID=deal,Movement_ID=deal+"-"+key,Payroll_Season="2027",Transaction_Date=date,Player=name,From_Team_ID=frm,To_Team_ID=to,Status=status,Snapshot_Reconciliation="Unreconciled",Deal_Notes="Confirmed movement; salary/CBT not reconciled. Prospect value may be unavailable.",Source="MLB.com",Source_URL=e["Source"]))
            tk.add((key,frm,to));added_t+=1
        elif (key,to) not in sk:
            sign.append(dict(Signing_ID="2026-"+key,Player=name,Position=e["Position"],Previous_Team_ID=frm,New_Team_ID=to,Reported_Date=date,Status=status,Source="MLB.com tracker; date is review snapshot unless independently established; salary and CBT not reconciled.",Source_URL=e["Source"]))
            sk.add((key,to));added_s+=1
    pack("data/free_agency_tracker.csv",sign);pack("data/trade_history.csv",trades)
    (ROOT/"site"/"app.json").write_text(json.dumps(bundle,ensure_ascii=False,separators=(",",":")))
    print("Additional tracker rows",added_s,added_t)
    # Retain all historical seasons, but mark the methodology break.
    for r in history:r["Model_Version"]="Historical Retrosheet hWAR (recorded-error proxy)"
    allrows=history+current+forecasts
    assert len({(r["Season"],r["ID"]) for r in allrows})==len(allrows)
    for y in ("2026","2027"):
        group=sorted((r for r in allrows if r["Season"]==y),key=lambda r:-num(r["hWAR"]))
        for rank,r in enumerate(group,1):r["Rank"]=str(rank)
    assert all(num(r["Healthy_PA"])+1e-6>=num(r["PA"]) and num(r["Healthy_IP"])+1e-6>=num(r["IP"]) for r in forecasts)
    write(PLAYER/"players.csv",allrows)
    a=json.loads((PLAYER/"open_data_audit.json").read_text())
    a.update(history_rows=len(history)+len(current),forecast_rows=len(forecasts),model_version="2026-independent-trajectory-candidate",source_reuse_status="Original research estimates only; raw third-party inputs not bundled; source rights review not independently completed",matched_historical_ids=matched,season_counts=dict(Counter(r["Season"] for r in allrows)),reported_movement_events=moved,trajectory_validation={"PA_2026_RMSE":1.180555,"IP_2026_RMSE":.900646,"note":"Private research targets, not independent true WAR; selected 2022–25; 2026 held out."},crosswalk={"source":"Chadwick Baseball Bureau Persons Register","license":"ODC-BY 1.0","commit":REGISTER},limitation="2015–25 public model differs from 2026 independent research; totals are not exactly comparable. Basic 2026 counting statistics are from the Nov 25 research snapshot and reconcile to hWAR exposures; final official totals have not been independently cross-checked. No proprietary tracking export or verified roster export.")
    a["counting_stats_2026"]={"source":"Saved November 25 research snapshot (MLBDB and public box-score inputs)","rows":1472,"batting_rows":751,"pitching_rows":868,"rates":"Calculated from counts","status":"Exposure reconciled; not independently verified against final official statistics","source_terms":"https://www.mlbdb.com/terms"}
    (PLAYER/"open_data_audit.json").write_text(json.dumps(a,indent=2))
    with (PLAYER/"NOTICE.txt").open("a") as f:f.write("\nPlayer identifiers: Chadwick Baseball Bureau Persons Register, ODC-BY 1.0, https://github.com/chadwickbureau/register.\n2026/27: original provisional estimates; incomplete fielding and source review.\n")
    print("Integrated rows",len(allrows),"crosswalk matches",matched,"movement events",moved)
if __name__=="__main__":merge()
