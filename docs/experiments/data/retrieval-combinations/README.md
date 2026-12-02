# Combinazioni per il retrieval di skill, agent e comandi

Questo esperimento riusa il corpus esteso da 590 elementi del [run precedente](../retrieval-it-recheck/README.md). Le metriche si riferiscono a un hook locale per prompt singolo e a un prototipo offline. Non misurano se un client abbia poi usato la capability durante la risposta.

## Dati

Lo screening usa 324 casi provenienti dalle suite storiche e dalle precedenti conferme. Il classificatore di intento e il ranker sono addestrati solo su `dev`, `it`, `prior-it`, `prior-en`. Ogni politica apprende soltanto dai punteggi del proprio backend e dai segnali lessicali. Le righe di queste partizioni rimangono nel report con risultati in-sample. I positivi con più etichette alternative restano positivi se viene trovata almeno un'alternativa.

La conferma usa 53 richieste nuove, 34 IT e 19 EN. Le coppie IT/EN sullo stesso tema sono analizzate per lingua. I due casi multi IT e il caso multi EN richiedono entrambi i gruppi dichiarati nel TSV. `cases.tsv` è stato congelato prima del primo screening (SHA-256 `50abcd73469c9ee43f3acff7b4965cc61d7607458c7614edb5db18793cb3cf61`). I casi sono sintetici e ora riutilizzabili come replay.

## Come riprodurre

Eseguire dalla root di FastSkillRetrieval. Prima ricostruire l'indice esteso e scaricare i modelli e5 e MiniLM ONNX seguendo la [ricetta precedente](../retrieval-it-recheck/README.md). Le prove lessicali usano SQLite FTS5. Le prove neurali aggiungono PyTorch CPU, ONNX Runtime e modelli locali. Nessun prompt viene inviato a un'API.

```bash
run=.icm/retrieval-combinations
mkdir -p "$run"
cp -R docs/experiments/data/retrieval-combinations/. "$run/"

uv pip install --python .venv/bin/python scikit-learn==1.8.0 snowballstemmer==3.0.1 transformers==4.57.6
uv pip install --python .venv/bin/python --index-url https://download.pytorch.org/whl/cpu \
  --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match torch==2.10.0+cpu

get_model() {
  local dir="$run/models/$1"
  local url="https://huggingface.co/$2/resolve/$3"
  mkdir -p "$dir"
  for f in config.json tokenizer.json tokenizer_config.json; do
    curl -fsSL "$url/$f" -o "$dir/$f" || return
  done
  curl -fsSL "$url/model.safetensors?download=true" -o "$dir/model.safetensors"
}
get_model tool Lux1997/Tool-Embed-0.6B 103d16d3593dec6c6f2217be620febb846932f6a
get_model qwen Qwen/Qwen3-Embedding-0.6B 97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3

export OPENBLAS_NUM_THREADS=1
node "$run/00_inputs/prepare.cjs"
.venv/bin/python "$run/01_screen/lexical.py"
for model in e5 tool qwen; do
  .venv/bin/python "$run/01_screen/embedding.py" "$model"
done
.venv/bin/python "$run/01_screen/multifield.py"
.venv/bin/python "$run/01_screen/latency.py"
.venv/bin/python "$run/01_screen/rank.py" --lexical-only
.venv/bin/python "$run/01_screen/rank.py"
.venv/bin/python "$run/01_screen/cross.py"
.venv/bin/python "$run/01_screen/graph_probe.py"

node "$run/00_inputs/prepare.cjs" --confirm
.venv/bin/python "$run/01_screen/lexical.py" --confirm
for model in e5 tool qwen; do
  .venv/bin/python "$run/01_screen/embedding.py" "$model" --confirm
done
.venv/bin/python "$run/01_screen/multifield.py" --confirm
.venv/bin/python "$run/01_screen/rank.py" --confirm
.venv/bin/python "$run/01_screen/graph_probe.py" --confirm
.venv/bin/python "$run/03_results/summarize.py"
```

`rank.py` salva metriche e predizioni. Il pool è quello interno e viene misurato a 5, 10, 20 e 30 elementi. I risultati suggeriti sono valutati separatamente. `named` conta positivi con almeno un risultato atteso, `allRequired` quelli con tutti i gruppi richiesti, `essentialFound` i gruppi trovati, `noise` i nomi fuori dalle alternative annotate e `negNamed` i negativi con almeno un suggerimento. I tag di tecnologia sono euristici. Il filtro testuale riconosce alcune richieste esplicite di trasformazione del testo. Le traduzioni archiviate coprono i set storici ma non la nuova conferma. Sui prompt senza traduzione il relativo canale è vuoto. Una prova supplementare misura Marian sulla conferma IT senza usarne i risultati per scegliere la politica di uscita.


## Traduzione prodotta sulla conferma IT

Eseguire dopo le prove principali. Usa Marian in locale con quattro beam.

```bash
uv pip install --python .venv/bin/python sentencepiece==0.2.1
model=$run/models/mt
url=https://huggingface.co/Helsinki-NLP/opus-mt-it-en/resolve/42556a0848fc726f4d27399f20b19ff6f01afe11
mkdir -p "$model"
for f in config.json generation_config.json tokenizer_config.json source.spm target.spm vocab.json pytorch_model.bin; do
  curl -fsSL "$url/$f?download=true" -o "$model/$f"
done
.venv/bin/python "$run/01_screen/translation.py"
```

## Tipo effettivo degli strumenti

L'adapter indicizza ogni definizione come `skill` nel registry SQLite. I tipi effettivi sono conservati nel file `sources.json` adiacente. Un controllo iniziale del nuovo benchmark aveva letto la colonna SQLite e scambiato tutti gli agent e i comandi per skill. Lo screening e la conferma sono stati ricalcolati usando il tipo effettivo, con le stesse 15 politiche congelate. Gli embedding dei descrittori sono rimasti riutilizzabili perché il testo codificato non conteneva quella colonna.
