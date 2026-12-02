"""Measure separately generated query translations on the frozen Italian cases."""
import json
import subprocess
from time import perf_counter

import numpy as np
import torch
from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

from lexical import ROOT, Index, catalog, interleave, rrf, unique
from rank import measure, name_list


def run():
    phase=ROOT/"02_confirm"
    cases=json.loads((phase/"lexical.json").read_text())["fresh-it"]
    upstream=json.loads((phase/"emb-e5multi.json").read_text())["ranks"]
    model_dir=ROOT/"models/mt"
    torch.set_num_threads(2)
    started=perf_counter()
    tokenizer=AutoTokenizer.from_pretrained(str(model_dir),local_files_only=True)
    model=AutoModelForSeq2SeqLM.from_pretrained(str(model_dir),local_files_only=True).eval()
    load_ms=(perf_counter()-started)*1000
    translations=[]
    times=[]
    with torch.inference_mode():
        for case in cases:
            started=perf_counter()
            encoded=tokenizer(case["prompt"],return_tensors="pt",truncation=True)
            generated=model.generate(**encoded,num_beams=4,max_new_tokens=128)
            translations.append(tokenizer.decode(generated[0],skip_special_tokens=True))
            times.append((perf_counter()-started)*1000)
    code = """const fs = require('node:fs');
      const h = require('./src/fastskillretrieval/assets/fsr-hook.cjs');
      process.stdout.write(JSON.stringify(JSON.parse(fs.readFileSync(0,'utf8')).map(h.queryTerms)));"""
    proc=subprocess.run(["node","-e",code],input=json.dumps(translations),text=True,check=True,capture_output=True)
    terms_list=json.loads(proc.stdout)
    index=Index(list(catalog()),"base")
    predictions={}
    for row,terms in zip(cases,terms_list):
        rank=row["ranks"]
        translated=index.search(terms)
        normalized=unique(row["terms"]+[en for _,options in row["options"] for en in options]+terms)
        b=rank["dual-bilingual"]
        dense=upstream[row["prompt"]]["e5-multifield"]
        no_mt=rrf(b,dense,weights=[1,.75])
        with_mt=rrf(b,translated,dense,weights=[1,.5,.75])
        result={
            "bm25":rank["bm25"],
            "concat":index.search(normalized),
            "separate-rrf":rrf(rank["bm25"],translated,weights=[1,.7]),
            "separate-quota":interleave(rank["bm25"],translated),
            "lexical-e5":no_mt,
            "lexical-e5-mt":with_mt,
        }
        for name,ranked in result.items():
            predictions.setdefault(name,[]).append(name_list(ranked,20))
    data={"modelLoadMs":load_ms,"translationP95Ms":float(np.percentile(times,95)),
          "variants":{name:measure(cases,ranks,pool=True) for name,ranks in predictions.items()},
          "translations":[{"prompt":row["prompt"],"translation":t} for row,t in zip(cases,translations)]}
    (phase/"metrics-translation.json").write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")
    print({k:v for k,v in data.items() if k!="translations"})


if __name__=="__main__":
    run()
