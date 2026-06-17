import csv
from collections import defaultdict

path = "/Users/suhaas/Documents/Developer/InsightPulse/data/kaggle_leads_scored.csv"
rows = list(csv.DictReader(open(path)))

total = len(rows)
converted = sum(1 for r in rows if r["converted"]=="1")
overall_conv_rate = converted / total * 100

ent = [r for r in rows if r["tier"]=="enterprise"]
mid = [r for r in rows if r["tier"]=="mid-market"]
smb = [r for r in rows if r["tier"]=="smb"]

def conv_pct(group):
    if not group: return 0
    return sum(1 for r in group if r["converted"]=="1") / len(group) * 100

def avg_score(group):
    if not group: return 0
    vals = [float(r["icp_score"]) for r in group if r.get("icp_score", "") != ""]
    return sum(vals) / len(vals) if vals else 0

print(f"total={total}")
print(f"converted={converted}")
print(f"overall_conv={overall_conv_rate:.1f}")
print(f"ent_n={len(ent)}, ent_conv={conv_pct(ent):.1f}, ent_avg={avg_score(ent):.1f}")
print(f"mid_n={len(mid)}, mid_conv={conv_pct(mid):.1f}, mid_avg={avg_score(mid):.1f}")
print(f"smb_n={len(smb)}, smb_conv={conv_pct(smb):.1f}, smb_avg={avg_score(smb):.1f}")

# ICP score distribution buckets
buckets = defaultdict(int)
for r in rows:
    s = r.get("icp_score", "")
    if s == "" or s is None:
        continue
    bucket = int(float(s) // 10) * 10
    buckets[bucket] += 1
for b in sorted(buckets.keys()):
    print(f"bucket_{b}={buckets[b]}")

# Conversion rate by lead origin
print()
print("=== By Lead Origin ===")
origins = defaultdict(lambda: [0,0])
for r in rows:
    o = r["Lead Origin"]
    origins[o][1] += 1
    origins[o][0] += 1 if r["converted"]=="1" else 0
for o, (conv, total_o) in sorted(origins.items(), key=lambda x: x[1][0]/max(x[1][1],1), reverse=True):
    print(f"origin_{o.replace(' ','_')}={conv}/{total_o}={conv/total_o*100:.1f}")

# Conversion rate by occupation
print()
print("=== By Occupation ===")
occs = defaultdict(lambda: [0,0])
for r in rows:
    o = r["What is your current occupation"]
    occs[o][1] += 1
    occs[o][0] += 1 if r["converted"]=="1" else 0
for o, (conv, total_o) in sorted(occs.items(), key=lambda x: x[1][0]/max(x[1][1],1), reverse=True):
    if total_o >= 50:
        print(f"occ_{o.replace(' ','_').replace('+','plus')}={conv}/{total_o}={conv/total_o*100:.1f}")

# Conversion rate by last activity
print()
print("=== By Last Activity ===")
acts = defaultdict(lambda: [0,0])
for r in rows:
    a = r["Last Activity"]
    acts[a][1] += 1
    acts[a][0] += 1 if r["converted"]=="1" else 0
for a, (conv, total_a) in sorted(acts.items(), key=lambda x: x[1][0]/max(x[1][1],1), reverse=True)[:8]:
    print(f"act_{a.replace(' ','_').replace(',','').replace('(','').replace(')','')[:20]}={conv}/{total_a}={conv/total_a*100:.1f}")
