"""Create a release candidate using only the existing public facts and licensed player data."""
import json,hashlib,csv,subprocess,sys,math
from collections import Counter
from pathlib import Path
root=Path.cwd()
public=Path(sys.argv[1])
out=Path(sys.argv[2])
existing=json.loads((public/"site/app.json").read_text())
code=["app.R","trade_ledger.R","scenario_accounting.R","bargaining_model.R","optimizer.R","research_validation.R","transaction_impact.R","transaction_ui.R","front_office_preview.R","matchup_preview.R","player_financial_bridge.R"]
player=["data/hwar_preview/players.csv","data/hwar_preview/open_data_audit.json","data/hwar_preview/NOTICE.txt"]
# The reviewed snapshot is an optional release input, not a rebuild.
# Never put private or unapproved source data in the public repository.
# Both its provenance review and the hashes of the approved exports are required.
reviewed=root/"release"/"reviewed_hwar"
approval=reviewed/"approval.json"
if reviewed.exists() and not approval.is_file():
    raise ValueError("Reviewed hWAR directory exists without its approval manifest")
if approval.is_file():
    review=json.loads(approval.read_text())
    assert review.get("public_use_approved") is True
    assert review.get("independent_validation_passed") is True
    assert review.get("reviewed_by") and review.get("review_date") and review.get("source_permissions")
    assert all(x.get("source") and x.get("public_display_basis") and x.get("evidence_url") for x in review["source_permissions"])
    assert review.get("model_version") and review.get("source_snapshot_sha256")
    expected_files={"players.csv","open_data_audit.json","NOTICE.txt"}
    assert set(review["files"])==expected_files
    for name in expected_files:
        assert hashlib.sha256((reviewed/name).read_bytes()).hexdigest()==review["files"][name], name
    paths={name:reviewed/Path(name).name for name in player}
else:
    paths={name:root/name for name in player}
allowed=[x for x in existing if x["name"] not in code+player]
assert all(x["name"].startswith("data/") or x["name"] in ("mlb_model1_project_data_2011_2025.csv","mlb_model2_project_data_2017_2025.csv") for x in allowed)
assert all("pickaleague" not in x["content"].lower() for x in allowed if x["name"].startswith("data/"))
files=allowed+[{"name":n,"type":"text","content":(root/n).read_text()} for n in code]+[{"name":n,"type":"text","content":paths[n].read_text()} for n in player]
assert len({x["name"] for x in files})==len(files)
audit=json.loads(paths[player[1]].read_text())
with paths[player[0]].open(encoding="utf-8") as f:
    reader=csv.DictReader(f)
    fields=set(reader.fieldnames or [])
    rows=list(reader)
assert len(rows)==audit["history_rows"]+audit["forecast_rows"]
assert all(x["Age"] and x["ID"] and x["Player"] for x in rows)
assert len({(x["ID"],x["Season"]) for x in rows})==len(rows)
seasons=Counter(x["Season"] for x in rows)
if approval.is_file():
    required={"Season","ID","Player","Teams","Position","Age","PA","IP","Hitting_hWAR","Pitching_hWAR","hWAR","OPS","ERA","Status","Rank","Healthy_hWAR","Healthy_PA","Healthy_IP","Defense_Coverage","Park_Coverage"}
    # Limit export to explicitly reviewed fields; raw provider columns are not approved by default.
    assert required<=fields<=set(review["approved_columns"])
    assert set(seasons)=={str(y) for y in range(2015,2028)}
    assert seasons["2026"]==review["season_counts"]["2026"]==1472
    assert seasons["2027"]==review["season_counts"]["2027"]==1472
    assert {x["ID"] for x in rows if x["Season"]=="2026"}=={x["ID"] for x in rows if x["Season"]=="2027"}
    for x in rows:
        if x["Season"] not in ("2026","2027"): continue
        vals=[float(x[k]) for k in ("PA","IP","Hitting_hWAR","Pitching_hWAR","hWAR")]
        assert all(math.isfinite(v) for v in vals) and min(vals[:2])>=0
        assert abs(vals[2]+vals[3]-vals[4])<1e-3
        if x["Season"]=="2027":
            healthy=[float(x[k]) for k in ("Healthy_PA","Healthy_IP","Healthy_hWAR")]
            assert all(math.isfinite(v) for v in healthy) and healthy[0]+1e-6>=vals[0] and healthy[1]+1e-6>=vals[1]
    assert audit.get("model_version")==review["model_version"]
    audit["release_mode"]="reviewed_2026_snapshot"
else:
    assert "2026" not in seasons, "2026 records require a separately reviewed public-use snapshot"
    audit["release_mode"]="retrosheet_2015_2025"
out.mkdir(parents=True,exist_ok=True)
payload=json.dumps(files,ensure_ascii=False,separators=(",",":")).encode()
(out/"app.json").write_bytes(payload)
(out/"manifest.json").write_text(json.dumps({"source_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"public_baseline_commit":subprocess.check_output(["git","-C",str(public),"rev-parse","HEAD"],text=True).strip(),"sha256":hashlib.sha256(payload).hexdigest(),"player_audit":audit,"files":[{"name":x["name"],"sha256":hashlib.sha256(x["content"].encode()).hexdigest()} for x in files]},indent=2))
print("Candidate",len(payload),"bytes",len(rows),"player records")
