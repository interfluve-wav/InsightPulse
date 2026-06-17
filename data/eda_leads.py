import csv
from collections import defaultdict

with open('/Users/suhaas/Documents/Developer/InsightPulse/data/kaggle_leads.csv', newline='', encoding='utf-8') as f:
    rows = list(csv.DictReader(f))

print(f"Total rows: {len(rows)}")
total_conv = sum(int(r['Converted']) for r in rows)
print(f"Overall conversion: {total_conv}/{len(rows)} = {total_conv/len(rows)*100:.1f}%")
print()

def conv_rate(col, val):
    subset = [r for r in rows if r[col] == val]
    if not subset:
        return 0, 0
    c = sum(int(r['Converted']) for r in subset)
    return c/len(subset)*100, len(subset)

print("=== Lead Origin ===")
for val in sorted(set(r['Lead Origin'] for r in rows)):
    rate, n = conv_rate('Lead Origin', val)
    print(f"  {val}: {rate:.1f}% ({n})")

print()
print("=== Lead Source (top 10) ===")
by_src = defaultdict(lambda: [0,0])
for r in rows:
    src = r['Lead Source']
    by_src[src][1] += 1
    by_src[src][0] += int(r['Converted'])
for src, (conv, total) in sorted(by_src.items(), key=lambda x: x[1][0]/max(x[1][1],1), reverse=True)[:10]:
    print(f"  {src}: {conv/total*100:.1f}% ({total})")

print()
print("=== Occupation ===")
for val in sorted(set(r['What is your current occupation'] for r in rows)):
    rate, n = conv_rate('What is your current occupation', val)
    print(f"  {val}: {rate:.1f}% ({n})")

print()
print("=== Last Activity (top 10) ===")
by_act = defaultdict(lambda: [0,0])
for r in rows:
    act = r['Last Activity']
    by_act[act][1] += 1
    by_act[act][0] += int(r['Converted'])
for act, (conv, total) in sorted(by_act.items(), key=lambda x: x[1][0]/max(x[1][1],1), reverse=True)[:10]:
    print(f"  {act}: {conv/total*100:.1f}% ({total})")

print()
print("=== Lead Quality ===")
for val in sorted(set(r['Lead Quality'] for r in rows)):
    rate, n = conv_rate('Lead Quality', val)
    print(f"  {val}: {rate:.1f}% ({n})")

print()
print("=== Tags (n>=50) ===")
for val in sorted(set(r['Tags'] for r in rows)):
    rate, n = conv_rate('Tags', val)
    if n >= 50:
        print(f"  {val}: {rate:.1f}% ({n})")

print()
print("=== TotalVisits ===")
visits_conv = [float(r['TotalVisits']) for r in rows if r['Converted']=='1' and r['TotalVisits']!='']
visits_noconv = [float(r['TotalVisits']) for r in rows if r['Converted']=='0' and r['TotalVisits']!='']
print(f"  Converted avg visits: {sum(visits_conv)/len(visits_conv):.1f}" if visits_conv else "  N/A")
print(f"  Not converted avg:  {sum(visits_noconv)/len(visits_noconv):.1f}" if visits_noconv else "  N/A")

print()
print("=== Page Views Per Visit ===")
pages_conv = [float(r['Page Views Per Visit']) for r in rows if r['Converted']=='1' and r['Page Views Per Visit']!='']
pages_noconv = [float(r['Page Views Per Visit']) for r in rows if r['Converted']=='0' and r['Page Views Per Visit']!='']
print(f"  Converted avg pages: {sum(pages_conv)/len(pages_conv):.1f}" if pages_conv else "  N/A")
print(f"  Not converted avg:  {sum(pages_noconv)/len(pages_noconv):.1f}" if pages_noconv else "  N/A")

print()
print("=== Asymmetrique Activity Score ===")
score_conv = [float(r['Asymmetrique Activity Score']) for r in rows if r['Converted']=='1' and r['Asymmetrique Activity Score']!='']
score_noconv = [float(r['Asymmetrique Activity Score']) for r in rows if r['Converted']=='0' and r['Asymmetrique Activity Score']!='']
print(f"  Converted avg score: {sum(score_conv)/len(score_conv):.1f}" if score_conv else "  N/A")
print(f"  Not converted avg:  {sum(score_noconv)/len(score_noconv):.1f}" if score_noconv else "  N/A")
