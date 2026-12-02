"""CPU embedding backends for offline candidate generation."""
import json
import sys
from pathlib import Path
from time import perf_counter

import numpy as np

from lexical import ROOT, build_fields, catalog


def e5():
    sys.path.insert(0, str(ROOT.parent/"retrieval-it/01_screen"))
    from neural import Model
    backend = Model(ROOT.parent/"retrieval-it/01_screen/models/e5")
    return backend.embed


def transformer(model_name):
    import torch
    from transformers import AutoModel, AutoTokenizer

    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    source = ROOT/"models"/model_name
    tokenizer = AutoTokenizer.from_pretrained(str(source), local_files_only=True, padding_side="right")
    model = AutoModel.from_pretrained(str(source), local_files_only=True, dtype=torch.bfloat16).eval()

    def encode(texts):
        result = []
        with torch.inference_mode():
            for start in range(0, len(texts), 12):
                inputs = tokenizer(texts[start:start+12], padding=True, truncation=True, max_length=160,
                                   return_tensors="pt")
                index = inputs.attention_mask.sum(dim=1) - 1
                hidden = model(**inputs, use_cache=False).last_hidden_state
                vec = hidden[torch.arange(len(index)), index].float()
                result.append(torch.nn.functional.normalize(vec, dim=-1).numpy())
                if len(texts) >= 200 and start % 120 == 0:
                    print(f"{model_name}: encoded {min(start+12,len(texts))}/{len(texts)}", flush=True)
        return np.concatenate(result)
    return encode


def run(model_name, confirm):
    rows = json.loads((ROOT/("02_confirm/cases-prepared.json" if confirm else "00_inputs/cases.json")).read_text())
    prompts = list(dict.fromkeys(row["prompt"] for data in rows.values() for row in data))
    records = sorted(catalog(), key=lambda r: r["name"])
    names = [r["name"] for r in records]
    cache = ROOT/"models"/f"{model_name}-catalog.npz"
    startup = perf_counter()
    encode = e5() if model_name == "e5" else transformer(model_name)
    load_ms = (perf_counter()-startup)*1000
    doc_variants = ("flat", "fields") if model_name == "e5" else ("fields",)
    if cache.exists():
        vectors = np.load(cache)
        assert vectors["names"].tolist() == names
    else:
        vectors = {"names": np.array(names)}
        for variant in doc_variants:
            texts = []
            for record in records:
                title, desc, when, tech, sections, _ = build_fields(record)
                if variant == "flat":
                    text = f"{title}: {record['raw']}"
                else:
                    text = f"{title}. Function: {desc}. When to use: {when}. Technologies: {tech}. Topics: {sections}"
                texts.append(("passage: " if model_name == "e5" else "") + text)
            started = perf_counter()
            vectors[variant] = encode(texts)
            print(f"{model_name}/{variant}: index {(perf_counter()-started):.1f}s", flush=True)
        np.savez_compressed(cache, **vectors)
    if model_name == "e5":
        query_inputs = ["query: " + prompt for prompt in prompts]
    else:
        query_inputs = ["Instruct: Given a user request, retrieve the relevant installed coding skill, agent, or command.\nQuery:"
                        + prompt for prompt in prompts]
    started = perf_counter()
    queries = encode(query_inputs)
    query_s = perf_counter()-started
    warm = []
    for query in query_inputs[:24]:
        started = perf_counter()
        encode([query])
        warm.append((perf_counter()-started)*1000)
    ranks = {prompt: {} for prompt in prompts}
    for variant in doc_variants:
        scores = queries @ vectors[variant].T
        for prompt, values in zip(prompts, scores):
            indices = np.argsort(-values, kind="stable")[:35]
            ranks[prompt][f"{model_name}-{variant}"] = [[names[i], round(float(values[i]), 6)] for i in indices]
    result = {"ranks": ranks, "modelLoadMs": load_ms, "queryBatchS": query_s, "warmP95Ms": float(np.percentile(warm,95))}
    output = ROOT/("02_confirm" if confirm else "01_screen")/f"emb-{model_name}.json"
    output.write_text(json.dumps(result,ensure_ascii=False)+"\n")
    print({k:round(v,2) for k,v in result.items() if k!="ranks"}, flush=True)


if __name__ == "__main__":
    run(sys.argv[1], "--confirm" in sys.argv)
