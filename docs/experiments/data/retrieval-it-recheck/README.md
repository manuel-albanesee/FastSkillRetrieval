# Riprodurre la verifica del retrieval italiano

I comandi si eseguono dalla root di FastSkillRetrieval, sul branch dell'esperimento, con Bash, Git, Node 24 e Python 3.13. L'indice, i modelli e le uscite vengono creati nella directory ignorata `.icm/retrieval-it/`. Usare un nuovo worktree per conservare un run precedente.

## Cataloghi e controllo

| Repository | Revisione |
|---|---|
| affaan-m/ECC | `4adeee6732a12d1540f49a4d50a38ce8c97f9a53` |
| manuel-albanesee/Caronte | `962cbd683fc4b36e70ea09bde39719d94016253b` |
| vercel/vercel-plugin | `49939fcb8bf48f36c1228c46e4ed8131451cd2f5` |
| cloudflare/skills | `ff191de7d903788eceaf516a514ae7d3b56b924a` |

ECC, Vercel e Cloudflare sono indicizzati come plugin di un profilo Claude locale isolato. Caronte è indicizzato come progetto. Gli SHA all'origine dei due hook sono `02d62bd31c23274c473f065d9d15712eaefad222` (main) e `da4f895a98a337d52579710e783ae08dd663831e` (branch).

```bash
uv sync --locked --extra dev
run=.icm/retrieval-it
mkdir -p "$run" .work
cp -R docs/experiments/data/retrieval-it-recheck/. "$run/"

git clone https://github.com/affaan-m/ECC.git .work/ECC
git clone https://github.com/manuel-albanesee/Caronte.git .work/Caronte
git clone https://github.com/vercel/vercel-plugin.git .work/vercel-plugin
git clone https://github.com/cloudflare/skills.git .work/cloudflare-skills
git -C .work/ECC checkout --detach 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
git -C .work/Caronte checkout --detach 962cbd683fc4b36e70ea09bde39719d94016253b
git -C .work/vercel-plugin checkout --detach 49939fcb8bf48f36c1228c46e4ed8131451cd2f5
git -C .work/cloudflare-skills checkout --detach ff191de7d903788eceaf516a514ae7d3b56b924a

for rev in 02d62bd da4f895; do
  git show "$rev:src/fastskillretrieval/assets/fsr-hook.cjs" > "$run/00_baseline/hook-$rev.cjs"
done
.venv/bin/python "$run/00_baseline/build.py"
.venv/bin/python "$run/00_baseline/build.py" --extended
.venv/bin/python "$run/01_screen/build-reviewed.py"
```

## Screening e conferme

```bash
eval_script=$run/01_screen/eval.cjs
node "$eval_script" screen
node "$eval_script" extend head it-df05 it-dismax
node "$eval_script" confirm head head-df05 head-min2 union-trim dismax-name-min2-w1
node "$eval_script" confirm2 head it-dismax
node "$run/01_screen/body.cjs" confirm

FSR_EXPERIMENT_CATALOG=fsr-extended node "$eval_script" screen \
  head main head-df05 head-min2 concat union-trim dismax-name-min2-w1 it-dismax
FSR_EXPERIMENT_CATALOG=fsr-extended node "$eval_script" confirm \
  head head-df05 head-min2 union-trim dismax-name-min2-w1
FSR_EXPERIMENT_CATALOG=fsr-extended node "$eval_script" confirm2 head it-dismax
node scripts/recall_at_k.cjs scripts/hook_eval_cases_it_blind.json --split holdout \
  --home "$run/00_baseline/fsr-extended" --trans docs/experiments/data/it_en_translations.json
```

`frozen.json` e `frozen2.json` fissano le varianti di ciascuna conferma. I digest SHA-256 dei casi prima dei confronti erano `fd55ae8a74c830ec11d48121f749caf5b680dcc15a8005d3fc68994d44d57e17` e `77ed17629fb3e23fef4c05260f2cf0b424dfc502eaa49f3ab2f39bfcac5c44de`. I risultati ora sono registrati nel ramo e questi casi servono come replay.

Nel TSV, `dev` e `it` sono le due partizioni del set italiano originario, `replay` è il set da 81 casi e `enLegacy` è il set storico misto da 22 richieste. Nei file di conferma `it` e `en` indicano la lingua. Le latenze lessicali sono per ricerca in processo, con SQLite già aperto. Le misure di `body.cjs` invocano `run()`, aprono l'indice e costruiscono il contesto. Il processo Node è già avviato in entrambi i casi.

## Modelli quantizzati

I pesi si scaricano solo per il benchmark. Servono 300 MB circa. L'export e5 usa AVX512 VNNI e il cross-encoder usa AVX2. I pin indicano le revisioni Hugging Face.

```bash
uv pip install --python .venv/bin/python onnxruntime==1.23.2 tokenizers==0.22.2 numpy==2.5.5
models=$run/01_screen/models
mkdir -p "$models"/{cross,e5}
cross=https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1/resolve/1427fd652930e4ba29e8149678df786c240d8825
e5=https://huggingface.co/intfloat/multilingual-e5-small/resolve/614241f622f53c4eeff9890bdc4f31cfecc418b3
curl -fsSL "$cross/tokenizer.json" -o "$models/cross/tokenizer.json"
curl -fsSL "$cross/onnx/model_quint8_avx2.onnx?download=true" -o "$models/cross/model.onnx"
curl -fsSL "$e5/tokenizer.json" -o "$models/e5/tokenizer.json"
curl -fsSL "$e5/onnx/model_qint8_avx512_vnni.onnx?download=true" -o "$models/e5/model.onnx"

base=$run/00_baseline
translations=docs/experiments/data/it_en_translations.json
node scripts/recall_at_k.cjs scripts/hook_eval_cases_it.json --split dev \
  --home "$base/fsr" --trans "$translations" --dump "$base/pool-dev.json"
node scripts/recall_at_k.cjs scripts/hook_eval_cases_it_blind.json --split holdout \
  --home "$base/fsr" --trans "$translations" --dump "$base/pool.json"
FSR_HOME="$PWD/$base/fsr" node scripts/e5_rrf_dump.cjs "$PWD" \
  scripts/hook_eval_cases_it.json dev "$base/e5-dev.json"
.venv/bin/python "$run/01_screen/neural.py"
```

| File | SHA-256 |
|---|---|
| cross/model.onnx | `6c2513767fb63d008a4377bef7a7a3555433d9436342bb53e35a3a72ffc52d4b` |
| cross/tokenizer.json | `62c24cdc13d4c9952d63718d6c9fa4c287974249e16b7ade6d5a85e7bbb75626` |
| e5/model.onnx | `dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88` |
| e5/tokenizer.json | `0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39` |

La fase neurale riusa le funzioni di valutazione del ramo. Le soglie vengono calcolate sul dev prima di misurare il replay. Il test CPU usa due thread ONNX, batch da 16 e tokenizzazione con limite di 256 token.
