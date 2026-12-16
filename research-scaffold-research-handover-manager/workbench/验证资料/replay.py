"""Usage: python 验证资料/replay.py <path to the archived NOAA JSON>"""
import json
from collections import Counter
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
from document_review import document_opinion
from doc_evidence import counts

body=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))['body']
summary=Counter()
for r in body['rounds']:
    for original in r['opinions']:
        raw=json.loads(original['reply_receipts'][-1]['text'])
        result=document_opinion(raw,body['result']['diagnostics']['facts'])
        summary.update(counts([result]))
        print(r['number'],original['slot'],result['citation_warnings'])
print(dict(summary))
